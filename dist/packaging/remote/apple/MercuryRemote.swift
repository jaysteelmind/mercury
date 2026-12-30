import Darwin
#if os(iOS)
import AppIntents
#endif
import Foundation
#if !os(visionOS)
import QuickLook
#endif
#if os(macOS)
import AppKit
#else
import UIKit
#endif
import SwiftUI
import UniformTypeIdentifiers
import WebKit
import UserNotifications
#if os(visionOS)
import PDFKit
import RealityKit
import simd
#endif

// Only native, authenticated relay reads schedule notifications. Keep the
// agent's text and project name off the lock screen and out of defaults.
@MainActor
final class InterventionNotifications: NSObject, UNUserNotificationCenterDelegate {
    static let shared = InterventionNotifications()
    private let center = UNUserNotificationCenter.current()
    private let preference = "mercury.interventions.enabled"
    private let history = "mercury.interventions.delivered"
    var enabled: Bool { UserDefaults.standard.bool(forKey: preference) }

    func start() {
        center.delegate = self
        #if os(iOS)
        center.setNotificationCategories([UNNotificationCategory(identifier: "mercury.intervention",
            actions: [], intentIdentifiers: [], options: [.allowInCarPlay])])
        #endif
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter,
        willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }

    func configure(_ enable: Bool) async throws -> Bool {
        if enable {
            var options: UNAuthorizationOptions = [.alert, .sound]
            #if os(iOS)
            options.insert(.carPlay)
            #endif
            guard try await center.requestAuthorization(options: options) else {
                UserDefaults.standard.set(false, forKey: preference)
                throw RemoteError("Allow Mercury Remote notifications in system settings.")
            }
        }
        UserDefaults.standard.set(enable, forKey: preference)
        return enable
    }

    func observe(_ inventory: RelayInventory) {
        let signals = inventory.sessions.flatMap { $0.signals ?? [] }
            .filter { ["ALARM", "ALERT"].contains($0.level) }
        deliver(signals)
    }

    func question(id: String, role: String) {
        deliver([MercurySignal(id: id, level: "QUESTION", role: role, text: "")])
    }

    private func deliver(_ incoming: [MercurySignal]) {
        guard enabled, !incoming.isEmpty else { return }
        let defaults = UserDefaults.standard
        var seen = defaults.stringArray(forKey: history) ?? []
        let known = Set(seen)
        let fresh = incoming.filter { !known.contains($0.id) }
        guard let first = fresh.first else { return }
        // Reserve IDs before yielding so multiple windows cannot notify twice.
        seen.append(contentsOf: fresh.map(\.id))
        defaults.set(Array(seen.suffix(512)), forKey: history)
        let content = UNMutableNotificationContent()
        content.categoryIdentifier = "mercury.intervention"
        if first.level == "QUESTION" {
            content.title = "Mercury question"
            content.body = "\(MercurySignal.name(first.role)) has a question."
        } else {
            let urgent = fresh.contains { $0.level == "ALARM" }
            content.title = urgent ? "Mercury ALARM" : "Mercury ALERT"
            content.body = urgent ? "Urgent intervention requested. Check Sessions." : "An agent needs your attention. Check Sessions."
        }
        content.sound = .default
        let ids = Set(fresh.map(\.id))
        let request = UNNotificationRequest(identifier: "mercury." + first.id, content: content, trigger: nil)
        center.add(request) { error in
            guard error != nil else { return }
            Task { @MainActor in
                let key = InterventionNotifications.shared.history
                let prior = UserDefaults.standard.stringArray(forKey: key) ?? []
                UserDefaults.standard.set(prior.filter { !ids.contains($0) }, forKey: key)
            }
        }
    }
}

@main
struct MercuryRemoteApp: App {
    @MainActor init() {
        InterventionNotifications.shared.start()
        #if os(iOS)
        MercuryShortcuts.updateAppShortcutParameters()
        WatchPhone.shared.start()
        #endif
    }
    var body: some SwiftUI.Scene {
        #if os(visionOS)
        WindowGroup("Mercury Remote", id: "workspace") {
            WorkspaceView()
        }
        .windowStyle(.plain)
        .defaultSize(width: 1120, height: 760)
        WindowGroup("Mercury Lead", id: "lead", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 720, height: 620)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.leading(workspace))
        }
        WindowGroup("Mercury Agent", id: "agent", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 690, height: 620)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.trailing(workspace))
        }
        WindowGroup("Mercury Monitor", id: "monitor", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 570, height: 315)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.below(workspace))
        }
        WindowGroup("Mercury Feed", id: "feed", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .defaultSize(width: 570, height: 315)
        .defaultWindowPlacement { _, context in
            guard let next = context.windows.first(where: { $0.id == "agent" || $0.id == "lead" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.below(next))
        }
        WindowGroup("Mercury Controls", id: "controls", for: PanelLocation.self) { $location in
            if let location {
                WorkspaceView(location: location, controlBar: true)
            }
        }
        .defaultSize(width: 810, height: 180)
        .defaultWindowPlacement { _, _ in WindowPlacement(.utilityPanel) }
        WindowGroup("Mercury Code Review", id: "review", for: PanelLocation.self) { $location in
            SpatialMercuryWindow(location: location)
        }
        .windowStyle(.plain)
        .defaultSize(width: 900, height: 660)
        .defaultWindowPlacement { _, context in
            guard let workspace = context.windows.first(where: { $0.id == "workspace" })
                    ?? context.windows.first(where: { $0.id == "controls" }) else {
                return WindowPlacement(nil)
            }
            return WindowPlacement(.above(workspace))
        }
        ImmersiveSpace(id: "curved-workspace", for: SpatialLayout.self) { $layout in
            if let layout {
                CurvedMercuryWorkspace(layout: layout).id(layout)
            }
        }
        .immersionStyle(selection: .constant(.mixed), in: .mixed)
        #elseif os(macOS)
        WindowGroup("Mercury Remote") {
            WorkspaceView()
        }
        .defaultSize(width: 1220, height: 820)
        .commands {
            CommandGroup(replacing: .help) {
                Button("Mercury Remote Help") { RemoteBridge.showHelp() }
            }
        }
        #else
        WindowGroup("Mercury Remote") {
            WorkspaceView()
        }
        .backgroundTask(.appRefresh(WatchPhone.refreshID)) {
            await WatchPhone.shared.refresh()
            await WatchPhone.shared.schedule()
        }
        #endif
    }
}

#if os(visionOS)
private struct SpatialLayout: Codable, Hashable {
    let panes: [PanelLocation]
}

@MainActor
private final class ImmersiveReview: ObservableObject {
    static let shared = ImmersiveReview()
    var workspace: PanelLocation?
    var previousWorkspace: PanelLocation?
    var restoreOverview = false
    @Published var file: PanelLocation?

    func show(_ location: PanelLocation) -> Bool {
        guard workspace?.host == location.host, workspace?.session == location.session else { return false }
        file = location
        return true
    }
}

private struct MonitorGrip: View {
    let handle: ArcPaneAdjustment.Handle
    let pointsPerMeter: CGFloat
    @Binding var adjustment: ArcPaneAdjustment
    @GestureState private var dragging = false
    @State private var origin: ArcPaneAdjustment?

    var body: some View {
        Image(systemName: handle == .move ? "arrow.up.and.down.and.arrow.left.and.right" : "arrow.up.right.and.arrow.down.left")
            .foregroundStyle(dragging ? Color.white : Color.mint)
            .frame(width: 60, height: 52)
            .contentShape(Rectangle())
            .hoverEffect()
            .accessibilityLabel(handle == .move ? "Move pane" : "Resize pane")
            .help(handle == .move ? "Drag to move this pane" : "Drag right or up to enlarge")
            .gesture(DragGesture(coordinateSpace: .global)
                .updating($dragging) { _, state, _ in state = true }
                .onChanged { value in
                    let start = origin ?? adjustment
                    if origin == nil { origin = start }
                    adjustment = start.dragged(handle, dx: value.translation.width / pointsPerMeter,
                                               dy: -value.translation.height / pointsPerMeter)
                })
            .onChange(of: dragging) { _, active in if !active { origin = nil } }
    }
}

private extension View {
    func immersivePane(cornerRadius: CGFloat) -> some View {
        let shape = RoundedRectangle(cornerRadius: cornerRadius)
        // Keep the glass highlight at the rim. Even during WebKit redraws the text has a solid backing.
        return background(Color.black)
            .clipShape(shape)
            .overlay {
                shape.strokeBorder(
                    LinearGradient(colors: [.white.opacity(0.7), .mint.opacity(0.18), .cyan.opacity(0.48)],
                                   startPoint: .topLeading, endPoint: .bottomTrailing),
                    lineWidth: 1.5
                )
                .allowsHitTesting(false)
                .accessibilityHidden(true)
            }
    }
}

@MainActor
private struct CurvedMercuryWorkspace: View {
    let layout: SpatialLayout
    @AppStorage("mercury-remote.monitor-radius") private var radius = 2.0
    @PhysicalMetric(from: .meters) private var pointsPerMeter: CGFloat = 1
    @Environment(\.dismissImmersiveSpace) private var dismissSpace
    @Environment(\.openWindow) private var openWindow
    @State private var adjustments: [String: ArcPaneAdjustment] = [:]
    @State private var adjustPanes = false
    @State private var selected = 0
    @State private var interacting: Int?
    @State private var attempts: [Int: Int] = [:]
    @StateObject private var monitor = MonitorDisplay()
    @ObservedObject private var review = ImmersiveReview.shared

    var body: some View {
        let shifts = layout.panes.map { adjustments[$0.pane] ?? ArcPaneAdjustment() }
        if let arc = MonitorLayout(radius: radius, adjustments: shifts) {
            workspace(arc)
        } else {
            Button("Close invalid workspace") { Task { await dismissSpace() } }
        }
    }

    private func workspace(_ arc: MonitorLayout) -> some View {
        let reviewFile = review.file
        let projected = monitor.projected
        let expanded = adjustPanes
        return RealityView { content, attachments in
            content.add(monitor.root)
            place(arc, &content, attachments, projected: projected)
        } update: { content, attachments in
            place(arc, &content, attachments, projected: projected)
        } attachments: {
            ForEach(layout.panes.indices, id: \.self) { index in
                Attachment(id: index) {
                    source(layout.panes[index], index: index, arc: arc)
                }
                Attachment(id: "grip-\(index)") {
                    controls(index, arc: arc)
                }
            }
            Attachment(id: "arc-controls") {
                monitorControls(arc, expanded: expanded)
            }
            Attachment(id: MonitorLayout.reviewIndex) {
                if let reviewFile {
                    source(reviewFile, index: MonitorLayout.reviewIndex, arc: arc).id(reviewFile)
                }
            }
            Attachment(id: "grip-\(MonitorLayout.reviewIndex)") {
                if reviewFile != nil { controls(MonitorLayout.reviewIndex, arc: arc) }
            }
        }
        .onChange(of: arc, initial: true) { _, value in monitor.arrange(value) }
        .onChange(of: reviewFile) { _, _ in
            if interacting == MonitorLayout.reviewIndex { interacting = nil }
        }
        .onAppear {
            review.workspace = layout.panes.first
            review.previousWorkspace = review.workspace
            RemoteBridge.setImmersiveWorkspaceVisible(true)
        }
        .onDisappear {
            review.file = nil
            review.workspace = nil
            RemoteBridge.setImmersiveWorkspaceVisible(false)
            if review.restoreOverview {
                review.restoreOverview = false
                openWindow(id: "workspace")
            }
        }
    }

    private func source(_ location: PanelLocation, index: Int, arc: MonitorLayout) -> some View {
        let diff = index == MonitorLayout.reviewIndex
        let width = diff ? arc.review.rect.width : MonitorLayout.paneWidth
        let height = diff ? arc.review.rect.height : MonitorLayout.paneHeight
        let project = !arc.isFlat && interacting != index && monitor.geometryError == nil
        let mirrored = project && monitor.projected.contains(index)
        return WorkspaceView(location: location, monitor: project ? monitor : nil,
                             slot: index, attempt: attempts[index, default: 0])
            .frame(width: width * pointsPerMeter, height: height * pointsPerMeter)
            .immersivePane(cornerRadius: 14)
            .allowsHitTesting(!mirrored)
            .accessibilityHidden(mirrored)
    }

    private func controls(_ index: Int, arc: MonitorLayout) -> some View {
        let diff = index == MonitorLayout.reviewIndex
        return HStack(spacing: 10) {
            if !diff { grip(index, handle: .move) }
            if !arc.isFlat && monitor.geometryError == nil {
                if let error = monitor.failures[index] {
                    Button("Retry") { attempts[index, default: 0] += 1 }.help(error)
                } else {
                    Button(interacting == index ? "Curve" : "Interact") {
                        interacting = interacting == index ? nil : index
                    }
                }
            }
            if diff {
                Button("Hide diff") { review.file = nil }
            } else {
                grip(index, handle: .resize)
            }
        }
        .padding(.horizontal, 6)
        .background(Color(red: 0.065, green: 0.115, blue: 0.12), in: Capsule())
    }

    private func monitorControls(_ arc: MonitorLayout, expanded: Bool) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if let message = monitor.geometryError { Text(message) }
            HStack(spacing: 12) {
                Image(systemName: "macwindow.on.rectangle").accessibilityHidden(true)
                Text("Monitor radius")
                Slider(value: $radius, in: 0.65...MonitorLayout.flat)
                    .accessibilityLabel("Monitor radius")
                    .frame(width: 150)
                Text(arc.isFlat ? "Flat" : arc.radius.formatted(.number.precision(.fractionLength(2))) + " m")
                    .monospacedDigit()
                    .frame(minWidth: 70)
                Button(expanded ? "Done" : "Adjust panes") { adjustPanes.toggle() }
                Button("Exit curve") { Task { await dismissSpace() } }
            }
            if expanded {
                let pane = layout.panes[selected].pane
                Picker("Pane", selection: $selected) {
                    ForEach(layout.panes.indices, id: \.self) { index in
                        Text(["Lead", "Review", "Status", "Live feed"][index]).tag(index)
                    }
                }
                .pickerStyle(.segmented)
                adjustmentSlider("Left or right", adjustment(pane, \.horizontal), in: -0.5...0.5)
                adjustmentSlider("Up or down", adjustment(pane, \.vertical), in: -0.35...0.35)
                adjustmentSlider("Closer or farther", adjustment(pane, \.depth), in: -0.5...0.45)
                adjustmentSlider("Size", adjustment(pane, \.scale), in: 0.65...1.35)
                HStack {
                    Button("Reset selected pane") { adjustments.removeValue(forKey: pane) }
                    Button("Reset all panes") { adjustments.removeAll() }
                }
            }
        }
        .padding(14)
        .glassBackgroundEffect()
    }

    private func grip(_ index: Int, handle: ArcPaneAdjustment.Handle) -> some View {
        let key = layout.panes[index].pane
        return MonitorGrip(handle: handle, pointsPerMeter: pointsPerMeter,
                           adjustment: Binding(get: { adjustments[key] ?? ArcPaneAdjustment() },
                                               set: { adjustments[key] = $0; selected = index }))
    }

    private func place(_ arc: MonitorLayout, _ content: inout RealityViewContent,
                       _ attachments: RealityViewAttachments, projected: Set<Int>) {
        func attach(_ entity: Entity) {
            if entity.parent == nil && !content.entities.contains(where: { $0 === entity }) { content.add(entity) }
        }
        if let controls = attachments.entity(for: "arc-controls") {
            attach(controls)
            controls.position = SIMD3(Float(arc.frame.midX), Float(arc.frame.minY - (adjustPanes ? 0.24 : 0.10)), -1.26)
        }
        let indices = Array(arc.panes.indices) + [MonitorLayout.reviewIndex]
        for index in indices {
            let diff = index == MonitorLayout.reviewIndex
            let panel = diff ? arc.review : arc.panes[index]
            let visible = !diff || review.file != nil
            let chord = arc.chord(panel)
            let rotation = simd_quatf(angle: chord.yaw, axis: SIMD3<Float>(0, 1, 0))
            if let source = attachments.entity(for: index) {
                attach(source)
                source.isEnabled = visible
                source.orientation = rotation
                let mirrored = projected.contains(index) && !arc.isFlat && monitor.geometryError == nil
                // Keep the same WKWebView mounted and refreshing behind its opaque face.
                // Returning to the curve clears keyboard focus.
                if mirrored {
                    source.scale = SIMD3(repeating: 0.001)
                    source.position = arc.point(panel.rect.midX, panel.rect.midY, depth: panel.depth - 0.02)
                } else {
                    let width = diff ? panel.rect.width : MonitorLayout.paneWidth
                    let height = diff ? panel.rect.height : MonitorLayout.paneHeight
                    source.scale = SIMD3(Float(chord.width / width), Float(panel.rect.height / height), 1)
                    source.position = chord.position
                }
            }
            if let grip = attachments.entity(for: "grip-\(index)") {
                attach(grip)
                grip.isEnabled = visible
                grip.orientation = rotation
                grip.position = arc.point(panel.rect.midX, panel.rect.maxY + MonitorLayout.gripHeight / 2,
                                          depth: panel.depth) + rotation.act(SIMD3(0, 0, 0.022))
            }
        }
    }

    private func adjustment(_ pane: String, _ key: WritableKeyPath<ArcPaneAdjustment, Double>) -> Binding<Double> {
        Binding(get: { (adjustments[pane] ?? ArcPaneAdjustment())[keyPath: key] }, set: {
            adjustments[pane, default: ArcPaneAdjustment()][keyPath: key] = $0
        })
    }

    private func adjustmentSlider(_ title: String, _ value: Binding<Double>, in range: ClosedRange<Double>) -> some View {
        HStack {
            Text(title).frame(width: 160, alignment: .leading)
            Slider(value: value, in: range).accessibilityLabel(title)
        }
    }
}

private struct SpatialMercuryWindow: View {
    let location: PanelLocation?
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        if let location {
            WorkspaceView(location: location)
        } else {
            Button("Open Mercury workspace") { openWindow(id: "workspace") }
        }
    }
}

private struct SpatialPDF: UIViewRepresentable {
    let document: PDFDocument
    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        view.autoScales = true
        view.document = document
        return view
    }
    func updateUIView(_ view: PDFView, context: Context) {
        if view.document?.documentURL != document.documentURL { view.document = document }
    }
}

private struct SpatialAssetPreview: View {
    let file: URL
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text(file.lastPathComponent).font(.headline).lineLimit(1)
                Spacer()
                ShareLink(item: file)
                Button("Done") { dismiss() }
            }
            if file.pathExtension.lowercased() == "pdf", let document = PDFDocument(url: file) {
                SpatialPDF(document: document)
            } else if let image = UIImage(contentsOfFile: file.path) {
                Image(uiImage: image).resizable().scaledToFit()
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let contents = try? Data(contentsOf: file, options: .mappedIfSafe),
                      let text = String(data: Data(contents.prefix(262_144)), encoding: .utf8) {
                ScrollView {
                    Text(text).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            } else {
                ContentUnavailableView("Preview unavailable", systemImage: "doc")
            }
        }
        .padding(24)
        .frame(minWidth: 560, minHeight: 360)
    }
}
#endif

private struct AssetDocument: FileDocument {
    static var readableContentTypes: [UTType] { [.data] }
    let name: String
    let data: Data

    init(name: String, data: Data) {
        self.name = name
        self.data = data
    }

    init(configuration: ReadConfiguration) throws {
        guard let bytes = configuration.file.regularFileContents else { throw CocoaError(.fileReadCorruptFile) }
        self.init(name: configuration.file.preferredFilename ?? "Document", data: bytes)
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        let file = FileWrapper(regularFileWithContents: data)
        file.preferredFilename = name
        return file
    }
}

@MainActor
private struct WorkspaceView: View {
    @Environment(\.openWindow) private var openWindow
    @Environment(\.dismiss) private var dismiss
    @StateObject private var bridge: RemoteBridge
    @State private var exportError: String?
    #if os(iOS)
    @State private var review: PanelLocation?
    #endif
    #if os(visionOS)
    @Environment(\.dismissWindow) private var dismissWindow
    @Environment(\.openImmersiveSpace) private var openImmersiveSpace
    private let isOverview: Bool
    private var monitor: MonitorDisplay?
    private var slot = 0
    private var attempt = 0

    init(location: PanelLocation, monitor: MonitorDisplay?, slot: Int, attempt: Int) {
        self.init(location: location, arcPanel: true)
        self.monitor = monitor
        self.slot = slot
        self.attempt = attempt
    }
    #endif

    init(location: PanelLocation? = nil, controlBar: Bool = false, arcPanel: Bool = false) {
        #if os(visionOS)
        isOverview = location == nil
        #endif
        _bridge = StateObject(wrappedValue: RemoteBridge(location: location, controlBar: controlBar, arcPanel: arcPanel))
    }

    var body: some View {
        WorkspaceWebView(bridge: bridge)
            .onAppear { [dismiss] in
                #if os(visionOS)
                if bridge.displaysImmersiveReview {
                    bridge.closeReview = { ImmersiveReview.shared.file = nil }
                } else {
                    bridge.closeReview = { dismiss() }
                }
                #else
                bridge.closeReview = { dismiss() }
                #endif
                #if os(iOS)
                let presentation = $review
                bridge.openReview = { presentation.wrappedValue = $0 }
                #elseif os(macOS)
                bridge.openReview = { ReviewWindow.open($0) }
                #else
                let open = openWindow
                bridge.openReview = { location in
                    #if os(visionOS)
                    if ImmersiveReview.shared.show(location) { return }
                    #endif
                    open(id: "review", value: location)
                }
                #endif
            }
            .fileExporter(isPresented: Binding(get: { bridge.exportDocument != nil },
                                                set: { if !$0 { bridge.exportDocument = nil } }),
                          document: bridge.exportDocument, contentType: .data,
                          defaultFilename: bridge.exportDocument?.name) { result in
                if case .failure(let error) = result { exportError = error.localizedDescription }
            }
            .alert("Cannot save document", isPresented: Binding(get: { exportError != nil },
                                                               set: { if !$0 { exportError = nil } })) {
                Button("OK") { exportError = nil }
            } message: { Text(exportError ?? "") }
        #if os(iOS)
            .sheet(item: $review) { WorkspaceView(location: $0) }
        #endif
        #if !os(visionOS)
            .quickLookPreview($bridge.previewURL)
        #endif
        #if os(macOS)
            .frame(minWidth: 570, minHeight: 420)
            .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                bridge.refreshOpenViews()
            }
        #endif
        #if os(visionOS)
            .task(id: monitor == nil ? nil : attempt) {
                if let monitor { await monitor.mirror(slot, source: bridge.spatialView) }
            }
            .sheet(isPresented: Binding(get: { bridge.previewURL != nil },
                                        set: { if !$0 { bridge.previewURL = nil } })) {
                if let file = bridge.previewURL { SpatialAssetPreview(file: file) }
            }
            .onAppear { [openWindow, dismissWindow, openImmersiveSpace, isOverview] in
                bridge.openSpatialWindow = { scene, location in
                    openWindow(id: scene, value: location)
                }
                bridge.hideReviews = {
                    ImmersiveReview.shared.file = nil
                    dismissWindow(id: "review")
                }
                bridge.showArc = { layout in
                    if case .opened = await openImmersiveSpace(id: "curved-workspace", value: layout) {
                        if isOverview, let first = layout.panes.first {
                            ImmersiveReview.shared.restoreOverview = true
                            openWindow(id: "controls", value: PanelLocation(host: first.host, session: first.session,
                                                                          name: first.name, pane: ""))
                            dismissWindow(id: "workspace")
                        }
                        return
                    }
                    throw RemoteError("The curved workspace could not be opened. Close any other immersive space and try again.")
                }
            }
        #endif
    }
}

#if os(macOS)
private struct WorkspaceWebView: NSViewRepresentable {
    let bridge: RemoteBridge
    func makeCoordinator() -> RemoteBridge { bridge }
    func makeNSView(context: Context) -> WKWebView { bridge.makeView() }
    func updateNSView(_ view: WKWebView, context: Context) {}
    static func dismantleNSView(_ view: WKWebView, coordinator: RemoteBridge) {
        coordinator.closePaneWindows()
    }
}
#else
private struct WorkspaceWebView: UIViewRepresentable {
    let bridge: RemoteBridge
    func makeUIView(context: Context) -> WKWebView { bridge.makeView() }
    func updateUIView(_ view: WKWebView, context: Context) {}
}
#endif

private enum RelayRoute: String {
    case sessions, snapshot, input, attachments, assets, file, changes, review, dashboard, sync, cutoff
}

#if os(macOS)
private struct CodeReview: Decodable {
    let project: String
    let original: String
    let modified: String
    let parent: String
    let selected: String
    let files: [String]
    let more: Bool
}
#endif

private struct PanelLocation: Codable, Hashable, Identifiable {
    let host: String
    let session: String
    let name: String
    let pane: String
    var path: String? = nil

    var key: String { host + "|" + session + "|" + pane }
    var id: String { key + "|" + (path ?? "") }
    var fields: [String: String] {
        var result = ["host": host, "session": session, "name": name, "pane": pane]
        result["path"] = path
        return result
    }
}

#if os(macOS)
// Reviews are auxiliary windows, not launchable/restorable app scenes. A saved
// review must never replace the main workspace when the Mac app starts.
@MainActor
private final class ReviewWindow: NSObject, NSWindowDelegate {
    private static var windows: [PanelLocation: ReviewWindow] = [:]
    private let location: PanelLocation
    private let window: NSWindow
    private let bridge: RemoteBridge

    static func open(_ location: PanelLocation) {
        let review: ReviewWindow
        if let existing = windows[location] {
            review = existing
        } else {
            review = ReviewWindow(location: location)
            windows[location] = review
        }
        if review.window.isMiniaturized { review.window.deminiaturize(nil) }
        review.window.makeKeyAndOrderFront(nil)
    }

    private init(location: PanelLocation) {
        self.location = location
        bridge = RemoteBridge(location: location)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 980, height: 680),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        super.init()
        window.isReleasedWhenClosed = false
        window.isRestorable = false
        window.tabbingMode = .disallowed
        window.minSize = NSSize(width: 570, height: 420)
        window.title = "Mercury Code Review"
        window.delegate = self
        bridge.openReview = { Self.open($0) }
        bridge.closeReview = { [weak self] in self?.window.close() }
        window.contentView = bridge.makeView()
        window.center()
    }

    func windowWillClose(_ notification: Notification) {
        Self.windows.removeValue(forKey: location)
    }
}

@MainActor
private final class PaneWindow: NSObject, NSWindowDelegate {
    let location: PanelLocation
    let window: NSWindow
    var state: [String: Any]
    var onClose: (([String: Any]) -> Void)?
    private let bridge = RemoteBridge()

    init(location: PanelLocation, title: String, state: [String: Any]) {
        self.location = location
        self.state = state
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 680, height: 630),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        super.init()
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 330, height: 260)
        window.title = title
        window.delegate = self
        bridge.paneWindow = self
        window.contentView = bridge.makeView()
        window.center()
    }

    func windowWillClose(_ notification: Notification) {
        onClose?(state)
    }
}
#endif

private func resolveDevice(_ host: String, suffix: String?) async -> String? {
    await Task.detached(priority: .userInitiated) {
        magicDNSHostname(for: host, lookup: host) ?? suffix.flatMap {
            magicDNSHostname(for: host, lookup: "\(host).\($0)")
        }
    }.value
}

private func magicDNSHostname(for shortName: String, lookup: String) -> String? {
    func qualifiedName(_ value: String) -> String? {
        let name = value.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
        return name.hasPrefix(shortName + ".") && name.hasSuffix(".ts.net") ? name : nil
    }

    var hints = addrinfo()
    hints.ai_flags = AI_CANONNAME
    hints.ai_family = AF_UNSPEC
    var result: UnsafeMutablePointer<addrinfo>?
    guard getaddrinfo(lookup, nil, &hints, &result) == 0, let first = result else { return nil }
    defer { freeaddrinfo(first) }

    let canonical = first.pointee.ai_canonname.flatMap { qualifiedName(String(cString: $0)) }
    var next = result
    let bufferLength = socklen_t(NI_MAXHOST)
    var buffer = [CChar](repeating: 0, count: Int(bufferLength))
    while let item = next {
        let record = item.pointee
        next = record.ai_next
        guard let address = record.ai_addr,
              getnameinfo(address, record.ai_addrlen, &buffer, bufferLength,
                          nil, 0, NI_NUMERICHOST) == 0 else { continue }
        let ip = String(cString: buffer).lowercased()
        let octets = ip.split(separator: ".")
        let tailscaleIPv4 = octets.count == 4 && octets[0] == "100" &&
            (Int(octets[1]).map { (64...127).contains($0) } ?? false)
        guard tailscaleIPv4 || ip.hasPrefix("fd7a:115c:a1e0:") else { continue }
        if let canonical { return canonical }
        if getnameinfo(address, record.ai_addrlen, &buffer, bufferLength,
                       nil, 0, NI_NAMEREQD) == 0,
           let name = qualifiedName(String(cString: buffer)) {
            return name
        }
    }
    return nil
}

private final class RefuseRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

#if os(iOS)
// The system Done accessory dismisses a web form without a Return event.
// Keep dismissal separate so switching apps or losing focus never sends text.
@MainActor
private final class PhoneWorkspace: WKWebView {
    private lazy var toolbar: UIToolbar = {
        let bar = UIToolbar()
        bar.sizeToFit()
        let hide = UIBarButtonItem(image: UIImage(systemName: "keyboard.chevron.compact.down"),
                                   style: .plain, target: self, action: #selector(hideKeyboard))
        hide.accessibilityLabel = "Hide keyboard"
        bar.items = [hide, UIBarButtonItem(systemItem: .flexibleSpace), send]
        return bar
    }()
    private lazy var send = UIBarButtonItem(image: UIImage(systemName: "checkmark.circle.fill"),
                                           style: .plain, target: self, action: #selector(sendPrompt))
    var promptID = 0 {
        didSet {
            send.isEnabled = promptID > 0
            send.accessibilityLabel = "Send message"
        }
    }

    override var inputAccessoryView: UIView? {
        send.isEnabled = promptID > 0
        return toolbar
    }

    @objc private func hideKeyboard() { endEditing(true) }

    @objc private func sendPrompt() {
        guard promptID > 0 else { return }
        callAsyncJavaScript("window.mercuryKeyboardSend(id)", arguments: ["id": promptID],
                            in: nil, in: .page) { result in
            if case .failure = result { NSLog("Mercury keyboard send unavailable") }
        }
    }
}
#endif

@MainActor
private final class RemoteBridge: NSObject, ObservableObject, WKNavigationDelegate {
    #if os(macOS)
    private var paneWindows: [String: PaneWindow] = [:]
    fileprivate weak var paneWindow: PaneWindow?
    private weak var workspaceView: WKWebView?
    #endif
    private let location: PanelLocation?
    private let controlBar: Bool
    private let arcPanel: Bool
    var openReview: ((PanelLocation) -> Void)?
    var closeReview: (() -> Void)?
    #if os(visionOS)
    weak var spatialView: WKWebView?
    var openSpatialWindow: ((String, PanelLocation) -> Void)?
    var hideReviews: (() -> Void)?
    var showArc: ((SpatialLayout) async throws -> Void)?
    private static var lastSpatialReview: [String: PanelLocation] = [:]
    private static var immersiveWorkspaceVisible = false
    private static var attemptedAutomaticImmersion = false
    var displaysImmersiveReview: Bool { arcPanel && location?.pane.isEmpty == true }

    fileprivate static func setImmersiveWorkspaceVisible(_ visible: Bool) {
        immersiveWorkspaceVisible = visible
        for view in views.allObjects {
            view.callAsyncJavaScript("window.mercuryImmersiveChanged?.(visible)", arguments: ["visible": visible],
                                     in: nil, in: .page, completionHandler: nil)
        }
    }
    #endif

    init(location: PanelLocation? = nil, controlBar: Bool = false, arcPanel: Bool = false) {
        self.location = location
        self.controlBar = controlBar
        self.arcPanel = arcPanel
        super.init()
    }
    private static let views = NSHashTable<WKWebView>.weakObjects()
    private static var appInfo: [String: String] {
        ["version": Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "",
         "build": Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? ""]
    }
    #if os(macOS)
    fileprivate static func showHelp() {
        let window = NSApp.keyWindow ?? NSApp.mainWindow
        let showVersion = {
            let help = NSAlert()
            let info = Self.appInfo
            help.messageText = "Mercury Remote Help"
            help.informativeText = "Version \(info["version"] ?? "") (build \(info["build"] ?? ""))"
            if let window { help.beginSheetModal(for: window) }
            else { _ = help.runModal() }
        }
        if let view = Self.views.allObjects.first(where: { $0.window == window && window != nil }) {
            view.evaluateJavaScript("Boolean(window.mercuryShowHelp?.())") { result, _ in
                if (result as? Bool) != true { showVersion() }
            }
        } else {
            showVersion()
        }
    }
    #endif
    private static var displayRevision = 0
    private let fontKey = "mercury-remote.font"
    private let fontSizeKey = "mercury-remote.font-size"
    private let modeKey = "mercury-remote.output-mode"
    private let themeKey = "mercury-remote.theme"

    private var displaySettings: [String: Any] {
        let defaults = UserDefaults.standard
        let savedSize = defaults.integer(forKey: fontSizeKey)
        #if os(visionOS)
        let standardSize = 17
        #else
        let standardSize = 14
        #endif
        return [
            "font": defaults.string(forKey: fontKey) ?? "",
            "fontSize": (10...36).contains(savedSize) ? savedSize : standardSize,
            "mode": defaults.string(forKey: modeKey) == "terminal" ? "terminal" : "conversation",
            "theme": defaults.string(forKey: themeKey) == "light" ? "light" : "dark",
            "revision": Self.displayRevision,
            "tabletLayout": defaults.string(forKey: "mercury-remote.tablet-layout") ?? "grid",
            "reviewGlass": defaults.object(forKey: "mercury-remote.review-glass") as? Bool ?? true,
        ]
    }

    @Published var exportDocument: AssetDocument?
    @Published var previewURL: URL? {
        didSet {
            if let previous = oldValue, previous != previewURL {
                try? FileManager.default.removeItem(at: previous.deletingLastPathComponent())
            }
        }
    }

    private let entry = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "Web")
    private var hosts: [String] {
        get { UserDefaults.standard.stringArray(forKey: RelayClient.hostsKey) ?? [] }
        set { UserDefaults.standard.set(newValue, forKey: RelayClient.hostsKey) }
    }
    #if os(macOS)
    private let sshAliasesKey = "mercury-remote.ssh-aliases"
    private var sshAliases: [String: String] {
        get { UserDefaults.standard.dictionary(forKey: sshAliasesKey) as? [String: String] ?? [:] }
        set { UserDefaults.standard.set(newValue, forKey: sshAliasesKey) }
    }
    #endif
    func makeView() -> WKWebView {
        let config = WKWebViewConfiguration()
        #if os(iOS) || os(visionOS)
        #if os(visionOS)
        let platform = "vision"
        #else
        let platform = UIDevice.current.userInterfaceIdiom == .pad ? "ipad" : "ios"
        #endif
        config.userContentController.addUserScript(WKUserScript(
            source: "window.mercuryPlatform = '\(platform)'",
            injectionTime: .atDocumentStart, forMainFrameOnly: true
        ))
        #endif
        config.userContentController.addScriptMessageHandler(WeakBridge(self), contentWorld: .page, name: "mercury")
        #if os(iOS)
        let view: WKWebView = platform == "ios" ? PhoneWorkspace(frame: .zero, configuration: config)
                                                : WKWebView(frame: .zero, configuration: config)
        #else
        let view = WKWebView(frame: .zero, configuration: config)
        #endif
        view.navigationDelegate = self
        Self.views.add(view)
        #if os(macOS)
        view.uiDelegate = self
        workspaceView = view
        #endif
        #if os(iOS) || os(visionOS)
        view.isOpaque = false
        view.scrollView.bounces = false
        #if os(visionOS)
        spatialView = view
        view.underPageBackgroundColor = .clear
        view.backgroundColor = .clear
        view.scrollView.backgroundColor = .clear
        #endif
        #endif
        if let entry {
            view.loadFileURL(entry, allowingReadAccessTo: entry.deletingLastPathComponent())
        } else {
            view.loadHTMLString("Mercury Remote is missing its bundled workspace files.", baseURL: nil)
        }
        return view
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url == entry ? .allow : .cancel)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url == entry,
              let payload = message.body as? [String: Any],
              let action = payload["action"] as? String else {
            replyHandler(nil, "Invalid app request")
            return
        }
        #if os(iOS)
        if action == "keyboardPrompt", let phone = message.webView as? PhoneWorkspace {
            phone.promptID = payload["id"] as? Int ?? 0
            replyHandler(true, nil)
            return
        }
        #endif
        Task {
            do {
                replyHandler(try await handle(action, payload), nil)
            } catch {
                replyHandler(nil, error.localizedDescription)
            }
        }
    }

    private func handle(_ action: String, _ payload: [String: Any]) async throws -> Any {
        #if os(iOS)
        if action == "voicePermissions" {
            MercuryShortcuts.updateAppShortcutParameters()
            return try await CarVoiceAudio.authorize()
        }
        if action == "carMicStatus" { return CarVoiceAudio.lastDiagnostic }
        if action == "setPhoneMic", let enabled = payload["enabled"] as? Bool {
            CarVoiceAudio.phoneMic = enabled
            return CarVoiceAudio.phoneMic
        }
        if action == "watchSpeechPermission" {
            return try await CarVoiceAudio.authorizeSpeech()
        }
        if action == "setOnlineSpeech", let enabled = payload["enabled"] as? Bool {
            CarVoiceAudio.allowOnline = enabled
            return CarVoiceAudio.allowOnline
        }
        if action == "voiceSelection" {
            guard let host = payload["host"] as? String, hosts.contains(host),
                  let id = payload["session"] as? String, let name = payload["name"] as? String else {
                throw RemoteError("Choose a connected session.")
            }
            VoiceRemote.select(VoiceSession(host: host, id: id, name: name))
            return true
        }
        #endif
        if action == "setNotifications", let enabled = payload["enabled"] as? Bool {
            return try await InterventionNotifications.shared.configure(enabled)
        }
        if action == "workspaceSettings" {
            var settings: [String: Any] = ["display": displaySettings, "cutoffControls": true, "reviewWindow": true,
                                          "githubLinks": true, "appInfo": Self.appInfo]
            #if os(visionOS)
            settings["immersiveWorkspace"] = true
            settings["immersiveActive"] = Self.immersiveWorkspaceVisible
            settings["immersiveAutoLaunch"] = !Self.attemptedAutomaticImmersion && !Self.immersiveWorkspaceVisible
            if location == nil, let previous = ImmersiveReview.shared.previousWorkspace {
                settings["preferredSession"] = previous.fields
            }
            #endif
            #if os(macOS)
            settings["vscodeReview"] = true
            settings["githubDesktopInstalled"] = githubDesktopApp != nil
            if let paneWindow {
                settings["pane"] = paneWindow.location.fields
                settings["state"] = paneWindow.state
            } else {
                settings["detached"] = paneWindows.values.map { $0.location.fields }
            }
            #endif
            if let location {
                settings[controlBar ? "controls" : location.pane.isEmpty ? "review" : "pane"] = location.fields
            }
            #if os(iOS)
            settings["onlineSpeech"] = CarVoiceAudio.allowOnline
            settings["phoneMic"] = CarVoiceAudio.phoneMic
            #endif
            settings["notifications"] = InterventionNotifications.shared.enabled
            settings["arcPanel"] = arcPanel
            return settings
        }
        if action == "fonts" { return fontFamilies() }
        if action == "openWebLink" {
            guard let address = payload["url"] as? String, address.count <= 8192,
                  let components = URLComponents(string: address),
                  ["http", "https"].contains(components.scheme?.lowercased() ?? ""),
                  let host = components.host, !host.isEmpty,
                  components.user == nil, components.password == nil,
                  let url = components.url else {
                throw RemoteError("This is not a valid web link.")
            }
            #if os(macOS)
            let opened = NSWorkspace.shared.open(url)
            #else
            let opened = await UIApplication.shared.open(url, options: [:])
            #endif
            guard opened else { throw RemoteError("Could not open the web link in your browser.") }
            return true
        }
        if action == "openGitHub" || action == "openGitHubDesktop" {
            guard let address = payload["url"] as? String, let branch = GitHubBranch(address) else {
                throw RemoteError("This Mercury project has no GitHub branch link.")
            }
            #if os(macOS)
            if action == "openGitHubDesktop" {
                guard let app = githubDesktopApp else { return false }
                _ = try await NSWorkspace.shared.open([branch.desktopURL], withApplicationAt: app,
                                                      configuration: NSWorkspace.OpenConfiguration())
                return true
            }
            let opened = NSWorkspace.shared.open(branch.webURL)
            #else
            guard action == "openGitHub" else { throw RemoteError("GitHub Desktop requires a Mac.") }
            let opened = await UIApplication.shared.open(branch.webURL, options: [:])
            #endif
            guard opened else { throw RemoteError("Could not open the GitHub branch.") }
            return true
        }
        if action == "setDisplay" {
            let defaults = UserDefaults.standard
            switch payload["setting"] as? String {
            case "font":
                guard let family = payload["value"] as? String, family.isEmpty || fontFamilies().contains(family) else {
                    throw RemoteError("That font is unavailable on this device.")
                }
                defaults.set(family, forKey: fontKey)
            case "fontSize":
                guard let size = payload["value"] as? Int, (10...36).contains(size) else {
                    throw RemoteError("Choose a text size from 10 to 36.")
                }
                defaults.set(size, forKey: fontSizeKey)
            case "mode":
                guard let mode = payload["value"] as? String, ["conversation", "terminal"].contains(mode) else {
                    throw RemoteError("Choose Conversation or Terminal.")
                }
                defaults.set(mode, forKey: modeKey)
            case "theme":
                guard let theme = payload["value"] as? String, ["light", "dark"].contains(theme) else {
                    throw RemoteError("Choose Light or Dark.")
                }
                defaults.set(theme, forKey: themeKey)
            case "tabletLayout":
                guard let layout = payload["value"] as? String, ["grid", "single"].contains(layout) else {
                    throw RemoteError("Choose one pane or four panes.")
                }
                defaults.set(layout, forKey: "mercury-remote.tablet-layout")
            case "reviewGlass":
                guard let glass = payload["value"] as? Bool else { throw RemoteError("Choose a review background.") }
                defaults.set(glass, forKey: "mercury-remote.review-glass")
            default:
                throw RemoteError("Unknown display setting.")
            }
            Self.displayRevision += 1
            let settings = displaySettings
            for view in Self.views.allObjects {
                view.callAsyncJavaScript("window.mercuryDisplayChanged?.(settings)", arguments: ["settings": settings],
                                         in: nil, in: .page, completionHandler: nil)
            }
            return settings
        }
        #if os(macOS)
        if action == "paneState", let paneWindow {
            paneWindow.state = panelState(payload)
            return true
        }
        if action == "redockSelf", let paneWindow {
            paneWindow.state = panelState(payload)
            paneWindow.window.close()
            return true
        }
        #endif
        if action == "copyText" {
            guard let text = payload["text"] as? String, !text.isEmpty else {
                throw RemoteError("There is no text to copy.")
            }
            #if os(macOS)
            NSPasteboard.general.clearContents()
            guard NSPasteboard.general.setString(text, forType: .string) else {
                throw RemoteError("Could not write to the clipboard.")
            }
            #else
            UIPasteboard.general.string = text
            #endif
            return true
        }
        #if os(macOS)
        if action == "pasteText" { return NSPasteboard.general.string(forType: .string) ?? "" }
        #else
        if action == "pasteText" { return UIPasteboard.general.string ?? "" }
        #endif
        if action == "hosts" {
            #if os(macOS)
            let aliases = sshAliases
            return hosts.map { ["address": $0, "sshAlias": aliases[$0] ?? ""] }
            #else
            return hosts.map { ["address": $0] }
            #endif
        }
        if action == "save" {
            let host = try await RelayEndpoint.find(payload["host"] as? String ?? "", saved: hosts,
                                                    lookup: resolveDevice) { address in
                try await RelayClient.request("sessions", address, [:])
            }
            if !hosts.contains(host) { hosts += [host] }
            return host
        }
        if action == "closeReview" {
            closeReview?()
            return true
        }
        guard let host = payload["host"] as? String, hosts.contains(host) else {
            throw RemoteError("Add this host before connecting.")
        }
        if action == "openReview" {
            guard let openReview, let session = payload["session"] as? String, !session.isEmpty,
                  let name = payload["name"] as? String, !name.isEmpty else {
                throw RemoteError("Choose a Mercury session to review.")
            }
            let review = PanelLocation(host: host, session: session, name: name, pane: "", path: payload["path"] as? String)
            #if os(visionOS)
            Self.lastSpatialReview[review.key] = review
            #endif
            openReview(review)
            return true
        }
        #if os(visionOS)
        if action == "showLastReview" {
            guard let session = payload["session"] as? String, let openReview,
                  let review = Self.lastSpatialReview[host + "|" + session + "|"] else { return false }
            openReview(review)
            return true
        }
        if action == "rememberReviewPath", var review = location, review.pane.isEmpty, !controlBar,
           let path = payload["path"] as? String, !path.isEmpty {
            review.path = path
            Self.lastSpatialReview[review.key] = review
            return true
        }
        if action == "hideReviews" {
            hideReviews?()
            return true
        }
        if action == "showArc" {
            guard let showArc, let session = payload["session"] as? String, !session.isEmpty,
                  let name = payload["name"] as? String, !name.isEmpty,
                  let panes = payload["panes"] as? [String], (1...4).contains(panes.count),
                  Set(panes).count == panes.count, panes.allSatisfy({ $0.range(of: #"^%[0-9]+$"#,
                    options: .regularExpression) != nil }) else {
                throw RemoteError("Choose a Mercury session to place on the curve.")
            }
            if payload["automatic"] as? Bool == true {
                guard !Self.attemptedAutomaticImmersion, !Self.immersiveWorkspaceVisible else { return false }
            }
            Self.attemptedAutomaticImmersion = true
            try await showArc(SpatialLayout(panes: panes.map {
                PanelLocation(host: host, session: session, name: name, pane: $0)
            }))
            return true
        }
        if action == "openSpatialWindow" {
            guard location == nil || controlBar,
                  let openSpatialWindow, let scene = payload["scene"] as? String,
                  ["lead", "agent", "monitor", "feed", "review", "controls"].contains(scene),
                  let session = payload["session"] as? String, !session.isEmpty,
                  let name = payload["name"] as? String, !name.isEmpty else {
                throw RemoteError("Choose a window in the Mercury workspace.")
            }
            let pane = payload["pane"] as? String ?? ""
            guard ["review", "controls"].contains(scene) ? pane.isEmpty :
                    pane.range(of: #"^%[0-9]+$"#, options: .regularExpression) != nil else {
                throw RemoteError("This Mercury pane could not be opened.")
            }
            openSpatialWindow(scene, PanelLocation(host: host, session: session, name: name, pane: pane))
            return true
        }
        #endif
        #if os(macOS)
        if ["detachPane", "redockPane", "focusPane"].contains(action) {
            guard paneWindow == nil, let session = payload["session"] as? String, !session.isEmpty,
                  let pane = payload["pane"] as? String,
                  pane.range(of: #"^%[0-9]+$"#, options: .regularExpression) != nil,
                  let name = payload["name"] as? String else {
                throw RemoteError("Choose a pane in the main workspace.")
            }
            let location = PanelLocation(host: host, session: session, name: name, pane: pane)
            if let existing = paneWindows[location.key] {
                if action == "redockPane" { existing.window.close() }
                else { existing.window.makeKeyAndOrderFront(nil) }
                return true
            }
            guard action == "detachPane" else { return false }
            let title = (payload["title"] as? String ?? "Mercury Remote") + " — " + name
            let detached = PaneWindow(location: location, title: title, state: panelState(payload))
            detached.onClose = { [weak self] state in
                guard let self else { return }
                self.paneWindows.removeValue(forKey: location.key)
                self.workspaceView?.callAsyncJavaScript(
                    "window.mercuryPanelReturned?.(panel, state)", arguments: ["panel": location.fields, "state": state],
                    in: nil, in: .page, completionHandler: nil
                )
                self.workspaceView?.window?.makeKeyAndOrderFront(nil)
            }
            paneWindows[location.key] = detached
            detached.window.makeKeyAndOrderFront(nil)
            return true
        }
        if action == "saveSSHAlias" {
            let alias = (payload["alias"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard alias.isEmpty || alias.range(of: #"^[A-Za-z0-9][A-Za-z0-9_.-]{0,252}\z"#,
                                               options: .regularExpression) != nil else {
                throw RemoteError("Enter the Host alias from your SSH config, such as spark1.")
            }
            sshAliases[host] = alias.isEmpty ? nil : alias
            return alias
        }
        if action == "openCodeReview" {
            guard let device = URLComponents(string: host)?.host?.split(separator: ".").first else {
                throw RemoteError("This host does not have a valid SSH name.")
            }
            let alias = sshAliases[host] ?? String(device)
            let data = try await RelayClient.request("review", host, payload)
            let review = try JSONDecoder().decode(CodeReview.self, from: data)
            var response: [String: Any] = ["project": review.project, "parent": review.parent,
                                           "selected": review.selected, "files": review.files,
                                           "more": review.more, "sshAlias": alias]
            do {
                try await launchCodeReview(review, sshAlias: alias)
            } catch {
                response["launchError"] = error.localizedDescription
            }
            return response
        }
        #endif
        if action == "remove" {
            hosts.removeAll { $0 == host }
            #if os(macOS)
            sshAliases.removeValue(forKey: host)
            #endif
            return true
        }
        if action == "preview" || action == "download" {
            guard let path = payload["path"] as? String, let name = path.split(separator: "/").last,
                  !name.hasPrefix("."), !name.contains("\0") else {
                throw RemoteError("This file cannot be previewed.")
            }
            let saving = action == "download"
            var query = payload
            query["download"] = saving ? "1" : "0"
            let data = try await RelayClient.request("file", host, query)
            guard data.count <= (saving ? 64 : 16) * 1024 * 1024 else {
                throw RemoteError(saving ? "Downloads are limited to 64 MB." : "Preview limit is 16 MB. Use Download.")
            }
            if saving {
                guard exportDocument == nil else { throw RemoteError("Finish saving the previous document first.") }
                exportDocument = AssetDocument(name: String(name), data: data)
                return true
            }
            let ext = (path as NSString).pathExtension.lowercased()
            if ["md", "mdown", "markdown", "mdx"].contains(ext), data.count <= 1024 * 1024,
               let text = String(data: data, encoding: .utf8) {
                return ["markdown": text]
            }
            let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            let file = directory.appendingPathComponent(String(name))
            do {
                try data.write(to: file, options: .atomic)
            } catch {
                try? FileManager.default.removeItem(at: directory)
                throw error
            }
            previewURL = file
            return true
        }
        var query = payload
        #if os(iOS)
        let watch = action == "snapshot" ? WatchPhone.shared.sample(host: host, id: payload["session"] as? String) : nil
        if watch != nil, let pane = query.removeValue(forKey: "pane") as? String {
            if query["history"] != nil { query["reflow"] = pane }
        }
        #endif
        let data = try await RelayClient.request(action, host, query)
        #if os(iOS)
        if let watch, let snapshot = try? JSONDecoder().decode(VoiceSnapshot.self, from: data) {
            WatchPhone.shared.observe(snapshot, for: watch)
        }
        #endif
        if action == "sessions" {
            let inventory = try JSONDecoder().decode(RelayInventory.self, from: data)
            #if os(iOS)
            WatchPhone.shared.observe(inventory, host: host)
            #endif
            InterventionNotifications.shared.observe(inventory)
            return ["sessions": inventory.labeled.map { item -> [String: Any] in
                ["id": item.id, "name": item.name, "signals": item.signals.map(\.fields)]
            }]
        }
        return try JSONSerialization.jsonObject(with: data)
    }

    private func fontFamilies() -> [String] {
        #if os(macOS)
        NSFontManager.shared.availableFontFamilies
        #else
        UIFont.familyNames
        #endif
    }

    #if os(macOS)
    private var githubDesktopApp: URL? {
        NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.github.GitHubClient")
    }

    private func launchCodeReview(_ review: CodeReview, sshAlias: String) async throws {
        guard let code = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.microsoft.VSCode") else {
            throw RemoteError("Install Visual Studio Code and its Remote – SSH extension to open the Mercury review.")
        }
        func remoteURI(_ path: String) -> String? {
            guard path.hasPrefix("/") else { return nil }
            var uri = URLComponents()
            uri.scheme = "vscode-remote"
            uri.host = "ssh-remote+" + sshAlias
            uri.path = path
            return uri.string
        }
        guard let project = remoteURI(review.project), let original = remoteURI(review.original),
              let modified = remoteURI(review.modified) else {
            throw RemoteError("The host did not return a valid Mercury review.")
        }
        let process = Process()
        process.executableURL = code.appendingPathComponent("Contents/Resources/app/bin/code")
        // File URIs also identify extensionless files, which VS Code treats as folders by default.
        process.arguments = ["--remote", "ssh-remote+" + sshAlias, "--folder-uri=\(project)",
                             "--diff", "--file-uri=\(original)", "--file-uri=\(modified)"]
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            process.terminationHandler = { process in
                if process.terminationStatus == 0 {
                    continuation.resume()
                } else {
                    continuation.resume(throwing: RemoteError("VS Code rejected the launch. Check Remote – SSH and the host alias \(sshAlias)."))
                }
            }
            do { try process.run() }
            catch { continuation.resume(throwing: RemoteError("Could not run the VS Code launcher: \(error.localizedDescription)")) }
        }
    }

    func refreshOpenViews() {
        for view in Self.views.allObjects {
            view.callAsyncJavaScript("window.mercuryForeground?.()", arguments: [:], in: nil,
                                     in: .page, completionHandler: nil)
        }
    }

    private func panelState(_ payload: [String: Any]) -> [String: Any] {
        let state = payload["state"] as? [String: Any] ?? [:]
        return ["draft": String((state["draft"] as? String ?? "").prefix(8192)),
                "scrollback": state["scrollback"] as? Bool ?? false,
                "hidden": state["hidden"] as? Bool ?? false]
    }

    func closePaneWindows() {
        workspaceView = nil
        for panel in Array(paneWindows.values) { panel.window.close() }
    }
    #endif
}

#if os(macOS)
extension RemoteBridge: WKUIDelegate {
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo) async -> [URL]? {
        guard frame.isMainFrame, frame.request.url == entry, let window = webView.window else { return nil }
        let picker = NSOpenPanel()
        picker.canChooseDirectories = false
        picker.allowsMultipleSelection = parameters.allowsMultipleSelection
        guard await picker.beginSheetModal(for: window) == .OK else { return nil }
        return picker.urls
    }
}
#endif

enum RelayClient {
    static let hostsKey = "mercury-remote.hosts"
    private static let network = makeSession(timeout: 20)
    private static let uploads = makeSession(timeout: 120)
    private static func makeSession(timeout: TimeInterval) -> URLSession {
        let config = URLSessionConfiguration.ephemeral
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 8
        config.timeoutIntervalForResource = timeout
        return URLSession(configuration: config, delegate: RefuseRedirects(), delegateQueue: nil)
    }

    static func request(_ name: String, _ host: String, _ payload: [String: Any]) async throws -> Data {
        guard let route = RelayRoute(rawValue: name) else {
            throw RemoteError("Unknown Mercury Remote request.")
        }
        guard var url = URLComponents(string: host) else { throw RemoteError("Invalid host address.") }
        url.path = "/v1/" + route.rawValue
        var keys = ["session", "pane", "history", "reflow", "path", "base", "context"]
        if route == .assets { keys += ["scope", "kind", "order", "reference"] }
        if route == .file { keys += ["scope", "download"] }
        url.queryItems = keys.compactMap { key in
            (payload[key] as? String).map { URLQueryItem(name: key, value: $0) }
        }
        url.percentEncodedQuery = url.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        guard let endpoint = url.url else { throw RemoteError("Invalid host address.") }
        var request = URLRequest(url: endpoint)
        let input = payload["input"]
        if route == .input || route == .attachments || route == .cutoff || (route == .dashboard && input != nil) {
            guard let input else { throw RemoteError("Invalid Mercury Remote request body.") }
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try JSONSerialization.data(withJSONObject: input, options: .withoutEscapingSlashes)
        } else if route == .review || route == .sync {
            request.httpMethod = "POST"
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let client = route == .attachments ? uploads : network
        let (data, response) = try await client.data(for: request)
        guard let response = response as? HTTPURLResponse, response.statusCode == 200 else {
            if (response as? HTTPURLResponse)?.statusCode == 401 {
                throw RemoteError("This host needs to be upgraded to Tailscale sign-in.")
            }
            if route == .attachments, (response as? HTTPURLResponse)?.statusCode == 404 {
                throw RemoteError("Refresh the session and check that this host has the attachments relay update.")
            }
            let body = (try? JSONSerialization.jsonObject(with: data)) as? [String: String]
            throw RemoteError(body?["error"] ?? "The relay did not accept the request. Check Tailscale Serve.")
        }
        return data
    }
}

@MainActor
private final class WeakBridge: NSObject, WKScriptMessageHandlerWithReply {
    weak var bridge: RemoteBridge?
    init(_ bridge: RemoteBridge) { self.bridge = bridge }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard let bridge else { replyHandler(nil, "The workspace closed."); return }
        bridge.userContentController(controller, didReceive: message, replyHandler: replyHandler)
    }
}
