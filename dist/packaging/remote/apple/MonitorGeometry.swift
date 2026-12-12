import CoreGraphics
import Foundation

struct ArcPaneAdjustment: Equatable {
    var horizontal = 0.0
    var vertical = 0.0
    var depth = 0.0
    var scale = 1.0

    enum Handle { case move, resize }

    func dragged(_ handle: Handle, dx: Double, dy: Double) -> Self {
        guard dx.isFinite, dy.isFinite else { return self }
        var next = self
        switch handle {
        case .move:
            next.horizontal = min(0.5, max(-0.5, horizontal + dx))
            next.vertical = min(0.35, max(-0.35, vertical + dy))
        case .resize:
            // The grip is above the centre. Drag right or up to enlarge.
            next.scale = min(1.35, max(0.65, scale + (dx + dy) / MonitorLayout.paneWidth))
        }
        return next
    }
}

/// Coordinates are metres of horizontal arc length and height above the floor.
/// Scan one to four rectangles per layout change. The diff never contributes to their union.
/// Use Double until the RealityKit boundary, and a half-angle formula near flat.
/// Each strip takes O(n) time and space for n = 64 segments. Tests check edge coverage,
/// cylinder radius, flat placement and UV continuity to within Float rounding.
struct MonitorLayout: Equatable {
    static let paneWidth = 0.74
    static let paneHeight = 0.41
    static let gripHeight = 0.062
    static let reviewIndex = 4
    static let segments = 64
    static let flat = 6.0

    struct Panel: Equatable {
        let rect: CGRect
        let depth: Double

        var footprint: CGRect {
            CGRect(x: rect.minX, y: rect.minY, width: rect.width, height: rect.height + gripHeight)
        }
    }

    let panes: [Panel]
    let frame: CGRect
    let backingDepth: Double
    let review: Panel
    let radius: Double

    init?(radius requested: Double, adjustments: [ArcPaneAdjustment]) {
        guard (1...4).contains(adjustments.count) else { return nil }
        let panels = adjustments.enumerated().map { index, shift in
            let x = (index.isMultiple(of: 2) ? -0.381 : 0.381) + shift.horizontal
            let y = (index < 2 ? 1.52 : 1.03) + shift.vertical
            let width = Self.paneWidth * shift.scale
            let height = Self.paneHeight * shift.scale
            // Keep overlapping surfaces with identical depth settings from flickering.
            return Panel(rect: CGRect(x: x - width / 2, y: y - height / 2, width: width, height: height),
                         depth: shift.depth - Double(index) * 0.001)
        }
        panes = panels
        let bounds = panels.reduce(CGRect.null) { $0.union($1.footprint) }.insetBy(dx: -0.014, dy: -0.014)
        frame = bounds
        backingDepth = min(0, panels.map(\.depth).min() ?? 0) - 0.012
        let width = min(1.28, max(0.84, bounds.width * 0.8))
        let diff = CGRect(x: bounds.midX - width / 2, y: bounds.maxY + 0.025,
                          width: width, height: width * 0.51)
        review = Panel(rect: diff, depth: 0.035)
        // Keep even a widely separated layout on the visible front of the cylinder.
        let extent = max(abs(bounds.minX), abs(bounds.maxX), abs(diff.minX), abs(diff.maxX))
        radius = min(Self.flat, max(0.65, requested.isFinite ? requested : 2, extent / 1.42))
    }

    var isFlat: Bool { radius >= Self.flat }

    func point(_ distance: Double, _ height: Double, depth: Double) -> SIMD3<Float> {
        let angle = isFlat ? 0 : distance / radius
        let halfSine = sin(angle / 2)
        return SIMD3(Float(isFlat ? distance : radius * sin(angle)), Float(height),
                     Float(-1.55 + depth + 2 * radius * halfSine * halfSine))
    }

    // Place the native input surface on the chord between the two edges of its arc.
    func chord(_ panel: Panel) -> (position: SIMD3<Float>, yaw: Float, width: Double) {
        let rect = panel.rect
        let a = point(rect.minX, rect.midY, depth: panel.depth)
        let b = point(rect.maxX, rect.midY, depth: panel.depth)
        // Convert the CoreGraphics width to Double before computing the chord 2r sin(theta/2).
        let arcLength = Double(rect.width)
        let halfAngle = arcLength / (2 * radius)
        let width = isFlat ? arcLength : 2 * radius * sin(halfAngle)
        let yaw = isFlat ? 0 : -Double(rect.midX) / radius
        return ((a + b) / 2, Float(yaw), width)
    }

    struct Strip {
        var vertices: [SIMD3<Float>] = []
        var uv: [SIMD2<Float>] = []
        var indices: [UInt32] = []
    }

    func strip(_ rect: CGRect, depth: Double) -> Strip {
        var result = Strip()
        // Adjacent quads share their edge vertices, including the two exact end columns.
        for column in 0...Self.segments {
            let u = Double(column) / Double(Self.segments)
            let x = rect.minX + u * rect.width
            result.vertices.append(point(x, rect.minY, depth: depth))
            result.vertices.append(point(x, rect.maxY, depth: depth))
            result.uv.append(contentsOf: [SIMD2(Float(u), 0), SIMD2(Float(u), 1)])
            if column < Self.segments {
                let i = UInt32(2 * column)
                result.indices.append(contentsOf: [i, i + 2, i + 1, i + 1, i + 2, i + 3])
            }
        }
        return result
    }

    var rim: [CGRect] {
        let thickness = 0.005
        return [CGRect(x: frame.minX, y: frame.minY, width: frame.width, height: thickness),
                CGRect(x: frame.minX, y: frame.maxY - thickness, width: frame.width, height: thickness),
                CGRect(x: frame.minX, y: frame.minY, width: thickness, height: frame.height),
                CGRect(x: frame.maxX - thickness, y: frame.minY, width: thickness, height: frame.height)]
    }
}
