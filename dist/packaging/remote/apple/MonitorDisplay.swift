#if os(visionOS)
import RealityKit
import SwiftUI
import WebKit

/// A native attachment is planar. Use one WebKit source per pane and project its
/// visible pixels onto a cylinder. Only the native source can send user input.
@MainActor
final class MonitorDisplay: ObservableObject {
    let root = Entity()
    private let backing = ModelEntity()
    private let edges = (0..<4).map { _ in ModelEntity() }
    private let faces = (0...MonitorLayout.reviewIndex).map { _ in ModelEntity() }
    private var owners: [Int: UUID] = [:]
    @Published private(set) var projected: Set<Int> = []
    @Published private(set) var failures: [Int: String] = [:]
    @Published private(set) var geometryError: String?

    init() {
        root.addChild(backing)
        for edge in edges { root.addChild(edge) }
        for face in faces {
            face.isEnabled = false
            root.addChild(face)
        }
    }

    private func mesh(_ strip: MonitorLayout.Strip) throws -> MeshResource {
        var descriptor = MeshDescriptor()
        descriptor.positions = MeshBuffers.Positions(strip.vertices)
        descriptor.textureCoordinates = MeshBuffers.TextureCoordinates(strip.uv)
        descriptor.primitives = .triangles(strip.indices)
        return try MeshResource.generate(from: [descriptor])
    }

    func arrange(_ layout: MonitorLayout) {
        do {
            let dark = UnlitMaterial(color: UIColor(red: 0.038, green: 0.065, blue: 0.073, alpha: 1))
            let mint = UnlitMaterial(color: UIColor(red: 0.18, green: 0.66, blue: 0.55, alpha: 1))
            backing.model = ModelComponent(mesh: try mesh(layout.strip(layout.frame, depth: layout.backingDepth)),
                                           materials: [dark])
            for (edge, rect) in zip(edges, layout.rim) {
                let strip = layout.strip(rect, depth: layout.backingDepth + 0.003)
                edge.model = ModelComponent(mesh: try mesh(strip), materials: [mint])
            }
            for index in layout.panes.indices {
                try arrangeFace(index, panel: layout.panes[index], layout: layout)
            }
            try arrangeFace(MonitorLayout.reviewIndex, panel: layout.review, layout: layout)
            root.isEnabled = true
            if geometryError != nil { geometryError = nil }
        } catch {
            root.isEnabled = false
            geometryError = "Using native panes. Adjust the radius to retry. \(error.localizedDescription)"
        }
    }

    private func arrangeFace(_ index: Int, panel: MonitorLayout.Panel, layout: MonitorLayout) throws {
        let resource = try mesh(layout.strip(panel.rect, depth: panel.depth))
        faces[index].model = ModelComponent(mesh: resource, materials: faces[index].model?.materials ?? [])
    }

    // SwiftUI cancels the owning task on focus, dismissal or source replacement.
    // A superseded capture must never replace a new file's texture or clear its state.
    func mirror(_ index: Int, source: WKWebView?) async {
        guard let source else {
            failures[index] = "Web view is still loading. Choose Retry to restore the curve."
            return
        }
        // The WebKit source must not accept keystrokes while it is behind the mesh.
        source.endEditing(true)
        let owner = UUID()
        owners[index] = owner
        failures[index] = nil
        let face = faces[index]
        defer {
            if owners[index] == owner {
                owners[index] = nil
                face.isEnabled = false
                face.model?.materials = []
                projected.remove(index)
            }
        }
        let options = TextureResource.CreateOptions(semantic: .color)
        var texture: TextureResource?
        do {
            while !Task.isCancelled && owners[index] == owner {
                if !source.isLoading && !source.bounds.isEmpty {
                    let config = WKSnapshotConfiguration()
                    config.snapshotWidth = NSNumber(value: Double(min(1200, source.bounds.width)))
                    let snapshot = try await source.takeSnapshot(configuration: config)
                    guard !Task.isCancelled, owners[index] == owner else { return }
                    guard let image = snapshot.cgImage else { throw CocoaError(.fileReadCorruptFile) }
                    if let texture {
                        try await texture.replace(using: image, options: options)
                    } else {
                        let resource = try await TextureResource(image: image, options: options)
                        guard !Task.isCancelled, owners[index] == owner else { return }
                        var material = UnlitMaterial()
                        material.color = .init(tint: .white, texture: .init(resource))
                        face.model?.materials = [material]
                        texture = resource
                        face.isEnabled = true
                        projected.insert(index)
                    }
                }
                // Match the workspace refresh interval. Never queue overlapping captures.
                try await Task.sleep(for: .milliseconds(750))
            }
        } catch {
            guard !Task.isCancelled, owners[index] == owner else { return }
            failures[index] = "Native view. Choose Retry to restore the curve. \(error.localizedDescription)"
        }
    }
}
#endif
