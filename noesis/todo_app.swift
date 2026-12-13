import AppKit
import ApplicationServices
import WebKit

// Transparent title bar strip: drags the window and zooms on double-click like a native title bar.
final class DragStrip: NSView {
    override func mouseDown(with event: NSEvent) {
        if event.clickCount == 2 { window?.performZoom(nil) } else { window?.performDrag(with: event) }
    }
}

private func axObserverCallback(_ observer: AXObserver, _ element: AXUIElement, _ notification: CFString, _ refcon: UnsafeMutableRawPointer?) {
    guard let refcon = refcon else { return }
    let manager = Unmanaged<WindowDockManager>.fromOpaque(refcon).takeUnretainedValue()
    manager.handleObservedNotification(notification as String)
}

// OS-level magnetic window docking manager: pairs official desktop apps seamlessly beside NOESIS's
// collapsed sidebar using macOS Accessibility APIs with bidirectional move/resize/activation sync.
// Never injects code, hooks processes, or intercepts network traffic.
final class WindowDockManager {
    private(set) var activeTool: String?
    private(set) var isCollapsedToSidebar = false
    private var activeBundleIds: [String] = []
    private var activeAppNames: [String] = []
    private var activePid: pid_t = 0
    private var managedBundleIds: Set<String> = []
    private var managedAppNames: Set<String> = []
    private var sidebarWidth: CGFloat = 208
    private var expandedWidth: CGFloat = 1440
    private let dockGap: CGFloat = 6
    private var retryTimer: Timer?
    private var retryRemaining = 0
    private var axObserver: AXObserver?
    private var observedPid: pid_t = 0
    private var suppressObserverUntil: CFAbsoluteTime = 0
    private var isFollowingExternal = false
    private weak var hostWindow: NSWindow?
    private var activationObserver: NSObjectProtocol?

    var onStateChange: (([String: Any]) -> Void)?
    var onSidebarModeChange: ((Bool) -> Void)?

    init() {
        activationObserver = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification,
            object: nil,
            queue: .main
        ) { [weak self] note in
            self?.handleAppActivated(note)
        }
    }

    deinit {
        detachObserver()
        if let obs = activationObserver {
            NSWorkspace.shared.notificationCenter.removeObserver(obs)
        }
    }

    func isAccessible(prompt: Bool) -> Bool {
        let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
        let options = [key: prompt] as CFDictionary
        return AXIsProcessTrustedWithOptions(options)
    }

    func openAccessibilitySettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility") {
            NSWorkspace.shared.open(url)
        }
    }

    func updateManaged(bundleIds: [String], appNames: [String]) {
        for bid in bundleIds where !bid.isEmpty { managedBundleIds.insert(bid) }
        for name in appNames where !name.isEmpty { managedAppNames.insert(name) }
    }

    func recordExpandedWidth(_ width: CGFloat) {
        if !isCollapsedToSidebar && width >= 640 {
            expandedWidth = width
        }
    }

    private func activateApp(_ app: NSRunningApplication) {
        if #available(macOS 14.0, *) {
            app.activate()
        } else {
            app.activate(options: [.activateIgnoringOtherApps])
        }
    }

    func dock(tool: String, bundleIds: [String], appNames: [String], sidebarWidth: CGFloat,
              launch: Bool, window: NSWindow) {
        cancelRetry()
        detachObserver()
        hostWindow = window
        recordExpandedWidth(window.frame.width)
        activeTool = tool
        activeBundleIds = bundleIds
        activeAppNames = appNames
        activePid = 0
        self.sidebarWidth = max(160, sidebarWidth)
        updateManaged(bundleIds: bundleIds, appNames: appNames)

        let accessible = isAccessible(prompt: false)
        hideOtherManagedApps(exceptBundleIds: Set(bundleIds), exceptNames: Set(appNames))

        if let app = findRunningApp(bundleIds: bundleIds, appNames: appNames) {
            if !accessible {
                expandFromSidebar(window: window)
                app.unhide()
                activateApp(app)
                emit(accessible: false, docked: false, running: true, launching: false,
                     message: "needs_accessibility")
                return
            }
            if engageMagneticDock(app: app, window: window) {
                emit(accessible: true, docked: true, running: true, launching: false, message: "docked")
            } else {
                expandFromSidebar(window: window)
                app.unhide()
                activateApp(app)
                scheduleRetry(window: window, attempts: 8)
                emit(accessible: true, docked: false, running: true, launching: true, message: "waiting_window")
            }
            return
        }

        expandFromSidebar(window: window)
        guard launch else {
            emit(accessible: accessible, docked: false, running: false, launching: false, message: "not_running")
            return
        }

        if let appURL = resolveAppURL(bundleIds: bundleIds, appNames: appNames) {
            let config = NSWorkspace.OpenConfiguration()
            config.activates = true
            NSWorkspace.shared.openApplication(at: appURL, configuration: config) { [weak self] _, _ in
                DispatchQueue.main.async {
                    guard let self = self, self.activeTool == tool else { return }
                    self.scheduleRetry(window: window, attempts: 14)
                }
            }
            emit(accessible: accessible, docked: false, running: false, launching: true, message: "launching")
        } else {
            emit(accessible: accessible, docked: false, running: false, launching: false, message: "not_installed")
        }
    }

    func undock(hideActive: Bool, window: NSWindow? = nil) {
        cancelRetry()
        detachObserver()
        if hideActive, activeTool != nil,
           let app = findRunningApp(bundleIds: activeBundleIds, appNames: activeAppNames) {
            app.hide()
        }
        activeTool = nil
        activeBundleIds = []
        activeAppNames = []
        activePid = 0
        if let win = window ?? hostWindow {
            expandFromSidebar(window: win)
        }
        emit(accessible: isAccessible(prompt: false), docked: false, running: false, launching: false,
             message: "undocked")
    }

    func syncGeometry(window: NSWindow) {
        guard !isFollowingExternal else { return }
        if !isCollapsedToSidebar {
            recordExpandedWidth(window.frame.width)
            return
        }
        guard activeTool != nil, isAccessible(prompt: false),
              let app = findRunningApp(bundleIds: activeBundleIds, appNames: activeAppNames) else { return }
        _ = positionApp(app, beside: window, activate: false)
    }

    func hideDocked() {
        guard activeTool != nil,
              let app = findRunningApp(bundleIds: activeBundleIds, appNames: activeAppNames) else { return }
        app.hide()
    }

    func resync(window: NSWindow) {
        guard let tool = activeTool else { return }
        dock(tool: tool, bundleIds: activeBundleIds, appNames: activeAppNames,
             sidebarWidth: sidebarWidth, launch: true, window: window)
    }

    func pasteToApp(bundleIds: [String], appNames: [String], text: String, autoSubmit: Bool,
                    completion: @escaping ([String: Any]) -> Void) {
        guard isAccessible(prompt: false) else {
            completion(["ok": false, "error": "needs_accessibility"])
            return
        }
        guard let app = findRunningApp(bundleIds: bundleIds, appNames: appNames) else {
            completion(["ok": false, "error": "app_not_running"])
            return
        }
        let pasteboard = NSPasteboard.general
        let previous = pasteboard.string(forType: .string)
        pasteboard.clearContents()
        pasteboard.setString(text, forType: .string)

        app.unhide()
        activateApp(app)

        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
            self.sendKey(keyCode: 9, flags: .maskCommand) // Cmd+V
            if autoSubmit {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.16) {
                    self.sendKey(keyCode: 36, flags: []) // Return
                    self.restorePasteboard(previous, expected: text)
                    completion(["ok": true, "autoSubmit": true])
                }
            } else {
                self.restorePasteboard(previous, expected: text)
                completion(["ok": true, "autoSubmit": false])
            }
        }
    }

    func emitCurrentState(message: String) {
        let running = activeTool != nil && findRunningApp(bundleIds: activeBundleIds, appNames: activeAppNames) != nil
        emit(accessible: isAccessible(prompt: false), docked: isCollapsedToSidebar, running: running,
             launching: false, message: message)
    }

    private func engageMagneticDock(app: NSRunningApplication, window: NSWindow) -> Bool {
        collapseToSidebar(window: window)
        guard positionApp(app, beside: window, activate: true) else {
            expandFromSidebar(window: window)
            return false
        }
        activePid = app.processIdentifier
        attachObserver(pid: app.processIdentifier)
        window.orderFrontRegardless()
        return true
    }

    private func collapseToSidebar(window: NSWindow) {
        guard !isCollapsedToSidebar else { return }
        recordExpandedWidth(window.frame.width)
        isFollowingExternal = true
        defer { isFollowingExternal = false }
        window.minSize = NSSize(width: sidebarWidth, height: 420)
        var frame = window.frame
        frame.size.width = sidebarWidth
        window.setFrame(frame, display: true, animate: false)
        isCollapsedToSidebar = true
        onSidebarModeChange?(true)
    }

    private func expandFromSidebar(window: NSWindow) {
        guard isCollapsedToSidebar else { return }
        isFollowingExternal = true
        defer { isFollowingExternal = false }
        var frame = window.frame
        let targetWidth = max(920, expandedWidth)
        frame.size.width = targetWidth
        if let visible = window.screen?.visibleFrame {
            if frame.maxX > visible.maxX {
                frame.origin.x = max(visible.minX, visible.maxX - targetWidth)
            }
            if frame.size.width > visible.width {
                frame.size.width = visible.width
                frame.origin.x = visible.minX
            }
        }
        window.minSize = NSSize(width: 720, height: 480)
        window.setFrame(frame, display: true, animate: false)
        isCollapsedToSidebar = false
        onSidebarModeChange?(false)
    }

    private func attachObserver(pid: pid_t) {
        detachObserver()
        var observer: AXObserver?
        guard AXObserverCreate(pid, axObserverCallback, &observer) == .success,
              let obs = observer else { return }
        let appElem = AXUIElementCreateApplication(pid)
        let refcon = Unmanaged.passUnretained(self).toOpaque()
        let notifications = [
            kAXMovedNotification,
            kAXResizedNotification,
            kAXWindowMiniaturizedNotification,
            kAXWindowDeminiaturizedNotification,
        ]
        for notif in notifications {
            AXObserverAddNotification(obs, appElem, notif as CFString, refcon)
        }
        CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(obs), .defaultMode)
        axObserver = obs
        observedPid = pid
    }

    private func detachObserver() {
        if let obs = axObserver {
            CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(obs), .defaultMode)
        }
        axObserver = nil
        observedPid = 0
    }

    fileprivate func handleObservedNotification(_ notification: String) {
        guard isCollapsedToSidebar, activePid > 0, let window = hostWindow else { return }
        if CFAbsoluteTimeGetCurrent() < suppressObserverUntil { return }
        if notification == (kAXWindowMiniaturizedNotification as String) {
            return
        }
        followDockedApp(window: window)
    }

    private func handleAppActivated(_ note: Notification) {
        guard isCollapsedToSidebar, let window = hostWindow,
              let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
        if app.processIdentifier == activePid {
            followDockedApp(window: window)
            // Keep NOESIS sidebar paired visibly beside the active tool without stealing keyboard focus.
            window.orderFrontRegardless()
        } else if app.processIdentifier == ProcessInfo.processInfo.processIdentifier {
            if let docked = findRunningApp(bundleIds: activeBundleIds, appNames: activeAppNames), !docked.isHidden {
                if let axWin = primaryAXWindow(for: docked.processIdentifier) {
                    AXUIElementPerformAction(axWin, kAXRaiseAction as CFString)
                }
            }
        }
    }

    private func followDockedApp(window: NSWindow) {
        guard activePid > 0, isAccessible(prompt: false),
              let primary = NSScreen.screens.first,
              let axWin = primaryAXWindow(for: activePid),
              let axRect = axWindowRect(axWin) else { return }

        // Convert Quartz top-left rect back to AppKit bottom-left coordinates.
        let appKitY = primary.frame.height - (axRect.origin.y + axRect.size.height)
        let targetX = axRect.origin.x - sidebarWidth - dockGap
        let targetHeight = max(420, axRect.size.height)
        expandedWidth = max(920, sidebarWidth + dockGap + axRect.size.width)

        let cur = window.frame
        if abs(cur.origin.x - targetX) < 1.0 && abs(cur.origin.y - appKitY) < 1.0
            && abs(cur.size.height - targetHeight) < 1.0 && abs(cur.size.width - sidebarWidth) < 1.0 {
            return
        }
        isFollowingExternal = true
        defer { isFollowingExternal = false }
        window.setFrame(NSRect(x: targetX, y: appKitY, width: sidebarWidth, height: targetHeight),
                        display: true, animate: false)
    }

    private func axWindowRect(_ element: AXUIElement) -> CGRect? {
        var posRef: CFTypeRef?
        var sizeRef: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXPositionAttribute as CFString, &posRef) == .success,
              AXUIElementCopyAttributeValue(element, kAXSizeAttribute as CFString, &sizeRef) == .success,
              let posVal = posRef, let sizeVal = sizeRef else { return nil }
        var origin = CGPoint.zero
        var size = CGSize.zero
        guard AXValueGetValue(posVal as! AXValue, .cgPoint, &origin),
              AXValueGetValue(sizeVal as! AXValue, .cgSize, &size),
              size.width > 120, size.height > 120 else { return nil }
        return CGRect(origin: origin, size: size)
    }

    private func restorePasteboard(_ previous: String?, expected: String) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.45) {
            let pb = NSPasteboard.general
            if pb.string(forType: .string) == expected {
                pb.clearContents()
                if let prev = previous { pb.setString(prev, forType: .string) }
            }
        }
    }

    private func sendKey(keyCode: CGKeyCode, flags: CGEventFlags) {
        guard let source = CGEventSource(stateID: .hidSystemState),
              let down = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: true),
              let up = CGEvent(keyboardEventSource: source, virtualKey: keyCode, keyDown: false) else { return }
        down.flags = flags
        up.flags = flags
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
    }

    private func cancelRetry() {
        retryTimer?.invalidate()
        retryTimer = nil
        retryRemaining = 0
    }

    private func scheduleRetry(window: NSWindow, attempts: Int) {
        cancelRetry()
        retryRemaining = attempts
        retryTimer = Timer.scheduledTimer(withTimeInterval: 0.35, repeats: true) { [weak self] timer in
            guard let self = self, self.activeTool != nil else { timer.invalidate(); return }
            self.retryRemaining -= 1
            if let app = self.findRunningApp(bundleIds: self.activeBundleIds, appNames: self.activeAppNames) {
                if !self.isAccessible(prompt: false) {
                    app.unhide()
                    self.activateApp(app)
                    self.cancelRetry()
                    self.emit(accessible: false, docked: false, running: true, launching: false,
                              message: "needs_accessibility")
                    return
                }
                if self.engageMagneticDock(app: app, window: window) {
                    self.cancelRetry()
                    self.emit(accessible: true, docked: true, running: true, launching: false, message: "docked")
                    return
                }
            }
            if self.retryRemaining <= 0 {
                self.cancelRetry()
                self.emit(accessible: self.isAccessible(prompt: false), docked: false,
                          running: self.findRunningApp(bundleIds: self.activeBundleIds, appNames: self.activeAppNames) != nil,
                          launching: false, message: "window_timeout")
            }
        }
    }

    private func emit(accessible: Bool, docked: Bool, running: Bool, launching: Bool, message: String) {
        onStateChange?([
            "accessible": accessible,
            "activeTool": activeTool ?? NSNull(),
            "docked": docked,
            "appRunning": running,
            "launching": launching,
            "message": message,
        ])
    }

    private func findRunningApp(bundleIds: [String], appNames: [String]) -> NSRunningApplication? {
        let running = NSWorkspace.shared.runningApplications
        for bid in bundleIds {
            if let match = running.first(where: { $0.bundleIdentifier == bid && !$0.isTerminated }) {
                return match
            }
        }
        for name in appNames {
            if let match = running.first(where: { $0.localizedName == name && !$0.isTerminated }) {
                return match
            }
        }
        return nil
    }

    private func resolveAppURL(bundleIds: [String], appNames: [String]) -> URL? {
        for bid in bundleIds {
            if let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bid) {
                return url
            }
        }
        let fm = FileManager.default
        let roots = [URL(fileURLWithPath: "/Applications"),
                     fm.homeDirectoryForCurrentUser.appendingPathComponent("Applications")]
        for root in roots {
            for name in appNames {
                let candidate = root.appendingPathComponent("\(name).app")
                if fm.fileExists(atPath: candidate.path) { return candidate }
            }
        }
        return nil
    }

    private func hideOtherManagedApps(exceptBundleIds: Set<String>, exceptNames: Set<String>) {
        let selfPid = ProcessInfo.processInfo.processIdentifier
        for app in NSWorkspace.shared.runningApplications where app.processIdentifier != selfPid && !app.isTerminated {
            let bid = app.bundleIdentifier ?? ""
            let name = app.localizedName ?? ""
            let isManaged = (!bid.isEmpty && managedBundleIds.contains(bid))
                || (!name.isEmpty && managedAppNames.contains(name))
            guard isManaged else { continue }
            let isTarget = (!bid.isEmpty && exceptBundleIds.contains(bid))
                || (!name.isEmpty && exceptNames.contains(name))
            if !isTarget && !app.isHidden {
                app.hide()
            }
        }
    }

    private func targetAXRect(for window: NSWindow) -> CGRect? {
        // Quartz/Accessibility origin is top-left of the primary screen (NSScreen.screens[0]).
        guard let primary = NSScreen.screens.first else { return nil }
        let frame = window.frame
        let x = frame.origin.x + sidebarWidth + dockGap
        let width = max(560, expandedWidth - sidebarWidth - dockGap)
        let height = max(420, frame.size.height)
        let y = primary.frame.height - (frame.origin.y + frame.size.height)
        return CGRect(x: x, y: y, width: width, height: height)
    }

    private func primaryAXWindow(for pid: pid_t) -> AXUIElement? {
        let appElem = AXUIElementCreateApplication(pid)
        var focusedRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(appElem, kAXFocusedWindowAttribute as CFString, &focusedRef) == .success,
           let focused = focusedRef, isStandardWindow(focused as! AXUIElement) {
            return (focused as! AXUIElement)
        }
        var mainRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(appElem, kAXMainWindowAttribute as CFString, &mainRef) == .success,
           let main = mainRef, isStandardWindow(main as! AXUIElement) {
            return (main as! AXUIElement)
        }
        var windowsRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(appElem, kAXWindowsAttribute as CFString, &windowsRef) == .success,
           let list = windowsRef as? [AXUIElement] {
            if let standard = list.first(where: { isStandardWindow($0) }) { return standard }
            return list.first
        }
        return nil
    }

    private func isStandardWindow(_ element: AXUIElement) -> Bool {
        var subroleRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(element, kAXSubroleAttribute as CFString, &subroleRef) == .success,
           let subrole = subroleRef as? String {
            return subrole == (kAXStandardWindowSubrole as String)
        }
        return true
    }

    private func positionApp(_ app: NSRunningApplication, beside window: NSWindow, activate: Bool = true) -> Bool {
        guard let rect = targetAXRect(for: window) else { return false }
        app.unhide()
        guard let target = primaryAXWindow(for: app.processIdentifier) else { return false }

        suppressObserverUntil = CFAbsoluteTimeGetCurrent() + 0.16

        var minRef: CFTypeRef?
        if AXUIElementCopyAttributeValue(target, kAXMinimizedAttribute as CFString, &minRef) == .success,
           let minimized = minRef as? Bool, minimized {
            AXUIElementSetAttributeValue(target, kAXMinimizedAttribute as CFString, kCFBooleanFalse)
        }

        var size = rect.size
        var origin = rect.origin
        if let sizeVal = AXValueCreate(.cgSize, &size) {
            AXUIElementSetAttributeValue(target, kAXSizeAttribute as CFString, sizeVal)
        }
        if let posVal = AXValueCreate(.cgPoint, &origin) {
            AXUIElementSetAttributeValue(target, kAXPositionAttribute as CFString, posVal)
        }
        if let sizeVal = AXValueCreate(.cgSize, &size) {
            AXUIElementSetAttributeValue(target, kAXSizeAttribute as CFString, sizeVal)
        }
        AXUIElementPerformAction(target, kAXRaiseAction as CFString)
        if activate {
            activateApp(app)
        }
        return true
    }
}

// Dock app for the todo board, daily logs and unified AI workbench.
// The Python CLI owns data and serving; this window hosts the page and magnetically pairs docked tools.
final class TodoApp: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
    private var window: NSWindow?
    private var webView: WKWebView?
    private let dragStrip = DragStrip()
    private let dockManager = WindowDockManager()
    private var server: Process?
    private var board: URL?
    private var buffer = ""
    private var titleObservation: NSKeyValueObservation?
    private var english = false
    private func text(_ zh: String, _ en: String) -> String { english ? en : zh }
    private let info = Bundle.main.infoDictionary ?? [:]

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.mainMenu = mainMenu()
        dockManager.onStateChange = { [weak self] payload in
            self?.pushJS("window.noesisDockState", payload: payload)
        }
        dockManager.onSidebarModeChange = { [weak self] collapsed in
            guard let self = self else { return }
            self.pushJS("window.noesisDockedMode", payload: ["collapsed": collapsed])
            if collapsed {
                self.setSidebarDragArea()
            }
        }
        let configuration = WKWebViewConfiguration()
        configuration.userContentController.add(self, name: "noesis")
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = self
        view.uiDelegate = self
        view.loadHTMLString("<body style='font:13px -apple-system;color:#8f959e;padding:40px'>正在启动…</body>", baseURL: nil)
        webView = view
        titleObservation = view.observe(\.title) { [weak self] view, _ in
            if let title = view.title, !title.isEmpty { self?.window?.title = title }
        }
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 820),
            styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
        window.title = "NOESIS"
        window.delegate = self
        // The page paints right up to the window edge, so the sidebar and header share one colour with the title bar.
        window.titlebarAppearsTransparent = true
        window.titleVisibility = .hidden
        window.backgroundColor = NSColor(calibratedRed: 0.968, green: 0.968, blue: 0.973, alpha: 1.0)
        let container = NSView()
        view.frame = container.bounds
        view.autoresizingMask = [.width, .height]
        container.addSubview(view)
        dragStrip.autoresizingMask = [.minYMargin]  // Stays pinned to the top edge as the window resizes.
        container.addSubview(dragStrip)
        window.contentView = container
        window.center()
        window.setFrameAutosaveName("NOESISTodoWindow")
        window.makeKeyAndOrderFront(nil)
        self.window = window
        setDragArea(width: 0, height: 0)
        NSApp.activate(ignoringOtherApps: true)
        startServer()
    }

    private func mainMenu() -> NSMenu {
        // WKWebView text fields only get ⌘C/⌘V/⌘A/⌘Z through an Edit menu.
        let menu = NSMenu()
        let app = NSMenu()
        app.addItem(withTitle: text("隐藏 NOESIS", "Hide NOESIS"), action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: text("退出 NOESIS", "Quit NOESIS"), action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenu(title: text("编辑", "Edit"))
        edit.addItem(withTitle: text("撤销", "Undo"), action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: text("重做", "Redo"), action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: text("剪切", "Cut"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: text("拷贝", "Copy"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: text("粘贴", "Paste"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: text("全选", "Select All"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        let view = NSMenu(title: text("显示", "View"))
        view.addItem(withTitle: text("刷新", "Reload"), action: #selector(reload), keyEquivalent: "r")
        let workbench = NSMenu(title: text("工作台", "Workbench"))
        let shortcuts: [(String, String, Selector)] = [
            (text("协同派发", "Multi Dispatch"), "0", #selector(shortcutDispatch)),
            (text("反重力", "Antigravity"), "1", #selector(shortcutTool1)),
            ("Codex", "2", #selector(shortcutTool2)),
            (text("CC", "Claude Code"), "3", #selector(shortcutTool3)),
            ("DSH", "4", #selector(shortcutTool4)),
        ]
        for (title, key, sel) in shortcuts {
            workbench.addItem(withTitle: title, action: sel, keyEquivalent: key)
        }
        for (title, submenu) in [("NOESIS", app), (edit.title, edit), (view.title, view), (workbench.title, workbench)] {
            let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            item.submenu = submenu
            menu.addItem(item)
        }
        return menu
    }

    @objc private func shortcutDispatch() { pushJS("window.noesisShortcut", payload: ["target": "dispatch"]) }
    @objc private func shortcutTool1() { pushJS("window.noesisShortcut", payload: ["target": "tool:antigravity"]) }
    @objc private func shortcutTool2() { pushJS("window.noesisShortcut", payload: ["target": "tool:codex"]) }
    @objc private func shortcutTool3() { pushJS("window.noesisShortcut", payload: ["target": "tool:claude_code"]) }
    @objc private func shortcutTool4() { pushJS("window.noesisShortcut", payload: ["target": "tool:dsh"]) }

    private func pushJS(_ fn: String, payload: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let json = String(data: data, encoding: .utf8) else { return }
        DispatchQueue.main.async {
            self.webView?.evaluateJavaScript("\(fn) && \(fn)(\(json))")
        }
    }

    private func setSidebarDragArea() {
        guard let view = window?.contentView else { return }
        // In collapsed magnetic sidebar mode, leave traffic lights clickable and let the top header drag both windows.
        dragStrip.frame = NSRect(x: 72, y: view.bounds.height - 68, width: max(40, view.bounds.width - 72), height: 68)
    }

    private func setDragArea(width: Double, height: Double) {
        if dockManager.isCollapsedToSidebar {
            setSidebarDragArea()
            return
        }
        guard let view = window?.contentView else { return }
        // Before the page reports its header, only the title bar band itself drags.
        let w = width > 0 ? CGFloat(width) : view.bounds.width
        let h = height > 0 ? CGFloat(min(height, 80)) : 28
        dragStrip.frame = NSRect(x: 0, y: view.bounds.height - h, width: min(w, view.bounds.width), height: h)
    }

    @objc private func reload() { if board != nil { webView?.reload() } }

    func windowDidMove(_ notification: Notification) {
        if let window = window { dockManager.syncGeometry(window: window) }
    }

    func windowDidResize(_ notification: Notification) {
        if let window = window {
            dockManager.syncGeometry(window: window)
            if dockManager.isCollapsedToSidebar { setSidebarDragArea() }
        }
    }

    func windowDidEndLiveResize(_ notification: Notification) {
        if let window = window { dockManager.syncGeometry(window: window) }
    }

    func windowDidMiniaturize(_ notification: Notification) {
        dockManager.hideDocked()
    }

    func windowDidDeminiaturize(_ notification: Notification) {
        if let window = window { dockManager.syncGeometry(window: window) }
    }

    private func sendLocalNotification(title: String, body: String, sound: Bool) {
        if sound { NSSound(named: NSSound.Name("Glass"))?.play() }
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        proc.arguments = [
            "-e", "on run argv",
            "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
            "-e", "end run",
            title, body,
        ]
        try? proc.run()
    }

    private func startServer() {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: info["NOESISExecutable"] as? String ?? "")
        process.arguments = ["todo", "--data-dir", info["NOESISDataDirectory"] as? String ?? "", "--no-open", "--exit-on-stdin-eof"]
        // The server exits when this pipe closes, so a crash here never leaves it running.
        process.standardInput = Pipe()
        let output = Pipe()
        process.standardOutput = output
        process.standardError = FileHandle.standardError
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let text = String(decoding: handle.availableData, as: UTF8.self)
            DispatchQueue.main.async { self?.consume(text) }
        }
        process.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.serverStopped() }
        }
        server = process
        do { try process.run() } catch { serverStopped() }
    }

    private func consume(_ text: String) {
        guard board == nil else { return }
        buffer += text
        guard let range = buffer.range(of: "http://127\\.0\\.0\\.1:[0-9]+/\\?token=[A-Za-z0-9_-]+", options: .regularExpression),
              let url = URL(string: String(buffer[range])) else { return }
        board = url
        buffer = ""
        webView?.load(URLRequest(url: url))
    }

    private func serverStopped() {
        guard server != nil else { return }
        server = nil
        let alert = NSAlert()
        alert.messageText = text("NOESIS 本机服务已停止", "The NOESIS local service stopped")
        alert.informativeText = text("请重新运行 scripts/install.sh 更新运行包，或运行 noesis doctor 检查数据目录。",
                                     "Re-run scripts/install.sh to update the runtime, or run noesis doctor to check the data directory.")
        alert.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        dockManager.undock(hideActive: false, window: window)
        let process = server
        server = nil
        process?.terminate()
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { return decisionHandler(.cancel) }
        if url.scheme == "about" || (board != nil && url.host == board?.host && url.port == board?.port) {
            return decisionHandler(.allow)
        }
        if ["http", "https"].contains(url.scheme?.lowercased() ?? "") { NSWorkspace.shared.open(url) }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: text("确定", "OK"))
        alert.addButton(withTitle: text("取消", "Cancel"))
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.runModal()
        completionHandler()
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, board != nil, let window = window,
              let body = message.body as? [String: Any],
              let action = body["action"] as? String else { return }
        switch action {
        case "dragArea":
            if let width = body["width"] as? Double, let height = body["height"] as? Double {
                setDragArea(width: width, height: height)
            }
        case "language":
            if let lang = body["lang"] as? String {
                english = lang == "en"
                NSApp.mainMenu = mainMenu()
            }
        case "registerManaged":
            let bids = body["bundleIds"] as? [String] ?? []
            let names = body["appNames"] as? [String] ?? []
            dockManager.updateManaged(bundleIds: bids, appNames: names)
            dockManager.emitCurrentState(message: "ready")
        case "dockTool":
            guard let tool = body["tool"] as? String else { return }
            let bids = body["bundleIds"] as? [String] ?? []
            let names = body["appNames"] as? [String] ?? []
            let sw = CGFloat(body["sidebarWidth"] as? Double ?? 208)
            let launch = body["launch"] as? Bool ?? true
            dockManager.dock(tool: tool, bundleIds: bids, appNames: names,
                             sidebarWidth: sw, launch: launch, window: window)
        case "undock":
            let hideActive = body["hideActive"] as? Bool ?? true
            dockManager.undock(hideActive: hideActive, window: window)
        case "resyncDock":
            dockManager.resync(window: window)
        case "checkAccessibility":
            let prompt = body["prompt"] as? Bool ?? false
            let ok = dockManager.isAccessible(prompt: prompt)
            dockManager.emitCurrentState(message: ok ? "accessible" : "needs_accessibility")
        case "openAccessibility":
            dockManager.openAccessibilitySettings()
        case "pasteToApp":
            let reqId = body["requestId"] as? String ?? ""
            let bids = body["bundleIds"] as? [String] ?? []
            let names = body["appNames"] as? [String] ?? []
            let content = body["text"] as? String ?? ""
            let autoSubmit = body["autoSubmit"] as? Bool ?? false
            dockManager.pasteToApp(bundleIds: bids, appNames: names, text: content, autoSubmit: autoSubmit) { [weak self] res in
                var out = res
                out["requestId"] = reqId
                self?.pushJS("window.noesisPasteResult", payload: out)
            }
        case "notifyDone":
            let title = body["title"] as? String ?? "NOESIS"
            let textBody = body["body"] as? String ?? ""
            let sound = body["sound"] as? Bool ?? false
            sendLocalNotification(title: title, body: textBody, sound: sound)
        case "pickFolder":
            let panel = NSOpenPanel()
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.allowsMultipleSelection = false
            panel.prompt = text("关联", "Link")
            panel.message = text("选择要关联的文件夹", "Choose a folder to link")
            panel.beginSheetModal(for: window) { [weak self] response in
                var result: [String: Any] = ["status": "cancelled"]
                if response == .OK, let url = panel.url { result = ["status": "picked", "path": url.path] }
                self?.pushJS("window.noesisPicked", payload: result)
            }
        default:
            break
        }
    }
}

if CommandLine.arguments.contains("--version") {
    print("NOESIS Todo 2")
} else {
    let app = NSApplication.shared
    let delegate = TodoApp()
    app.delegate = delegate
    app.run()
}
