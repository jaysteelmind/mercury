import CoreGraphics
import Foundation

@main
enum MonitorTests {
    static func main() {
        let initial = ArcPaneAdjustment()
        precondition(MonitorLayout(radius: 2, adjustments: []) == nil)
        precondition(MonitorLayout(radius: 2, adjustments: Array(repeating: initial, count: 5)) == nil)
        precondition(initial.dragged(.move, dx: .nan, dy: 0) == initial)
        precondition(initial.dragged(.resize, dx: 0, dy: .infinity) == initial)
        let normal = Array(repeating: initial, count: 4)
        let original = layout(2, normal)
        var changed = normal
        changed[0] = initial.dragged(.move, dx: -1, dy: 1).dragged(.resize, dx: 2, dy: 0)
        changed[3] = initial.dragged(.move, dx: 1, dy: -1).dragged(.resize, dx: -2, dy: 0)
        changed[2].depth = -0.5
        let extended = layout(2, changed)
        precondition(extended.frame.minX < original.frame.minX && extended.frame.maxX > original.frame.maxX)
        precondition(extended.frame.maxY > original.frame.maxY && extended.frame.minY < original.frame.minY)
        precondition(extended.review.rect.minY > original.review.rect.minY)
        precondition(changed[0].scale <= 1.35 && changed[3].scale >= 0.65)
        for radius in [0.65, 1, 2, 5.99, 6, Double.nan] {
            for count in 1...4 {
                for shifts in [normal, changed] {
                    let arc = layout(radius, Array(shifts.prefix(count)))
                    precondition(arc.isFlat == (radius >= MonitorLayout.flat))
                    precondition(arc.rim.count == 4)
                    let rim = arc.rim.reduce(CGRect.null) { $0.union($1) }
                    // Compare each outer edge to within one micrometre.
                    let tolerance: CGFloat = 0.000001
                    precondition(abs(rim.minX - arc.frame.minX) < tolerance && abs(rim.maxX - arc.frame.maxX) < tolerance)
                    precondition(abs(rim.minY - arc.frame.minY) < tolerance && abs(rim.maxY - arc.frame.maxY) < tolerance)
                    precondition(arc.rim.filter { $0.height > $0.width }.count == 2)
                    precondition(arc.review.rect.minY > arc.frame.maxY)
                    for panel in arc.panes {
                        precondition(arc.frame.contains(panel.footprint) && arc.backingDepth < panel.depth)
                    }
                    for panel in arc.panes + [arc.review] { check(panel, arc) }
                }
            }
        }
        print("Monitor geometry passed for 48 layouts")
    }

    static func layout(_ radius: Double, _ shifts: [ArcPaneAdjustment]) -> MonitorLayout {
        guard let result = MonitorLayout(radius: radius, adjustments: shifts) else {
            preconditionFailure("Valid layout rejected")
        }
        return result
    }

    static func check(_ panel: MonitorLayout.Panel, _ arc: MonitorLayout) {
        let mesh = arc.strip(panel.rect, depth: panel.depth)
        // Allow Float conversion error in metre coordinates and radius subtraction.
        let tolerance = 0.000002
        precondition(mesh.vertices.count == 2 * (MonitorLayout.segments + 1))
        precondition(mesh.indices.count == 6 * MonitorLayout.segments)
        precondition(mesh.indices.allSatisfy { Int($0) < mesh.vertices.count })
        precondition(mesh.uv.count == mesh.vertices.count)
        for column in 0...MonitorLayout.segments {
            let i = column * 2
            let p = mesh.vertices[i]
            let t = Double(column) / Double(MonitorLayout.segments)
            precondition(abs(Double(mesh.uv[i].x) - t) < tolerance && mesh.uv[i+1].y > mesh.uv[i].y)
            precondition(abs(Double(mesh.vertices[i+1].y - p.y) - Double(panel.rect.height)) < tolerance)
            let z = Double(p.z) + 1.55 - panel.depth
            if arc.isFlat {
                precondition(abs(z) < tolerance)
                let x = Double(panel.rect.minX) + t * Double(panel.rect.width)
                precondition(abs(Double(p.x) - x) < tolerance)
            } else {
                precondition(abs(hypot(Double(p.x), z - arc.radius) - arc.radius) < tolerance)
            }
        }
        let chord = arc.chord(panel)
        precondition(chord.width <= Double(panel.rect.width) + tolerance && chord.width > 0)
        let delta = mesh.vertices[2 * MonitorLayout.segments] - mesh.vertices[0]
        precondition(abs(hypot(Double(delta.x), Double(delta.z)) - chord.width) < tolerance)
        if !arc.isFlat {
            let centre = mesh.vertices[MonitorLayout.segments]
            precondition(hypot(Double(centre.x - chord.position.x), Double(centre.z - chord.position.z)) > tolerance)
        }
    }
}
