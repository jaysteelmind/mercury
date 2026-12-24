import Foundation

struct RemoteError: LocalizedError {
    let errorDescription: String?
    init(_ message: String) { errorDescription = message }
}

struct MercurySignal: Decodable, Equatable, Sendable {
    let id: String
    let level: String
    let role: String
    let text: String

    var title: String { "\(level) · \(Self.name(role))" }
    static func name(_ role: String) -> String {
        ["claude-code": "Claude", "codex": "Codex", "symi": "Symi"][role] ?? role
    }
    var fields: [String: String] { ["id": id, "level": level, "role": role, "text": text] }
}

struct RelayInventory: Decodable, Sendable {
    struct Item: Decodable, Sendable {
        let id: String
        let name: String
        let project: String?
        var signals: [MercurySignal]? = nil
    }
    let sessions: [Item]

    // Mercury creates provisional IDs as p-YYYYMMDD-HHMMSS with an optional counter.
    private static func title(_ item: Item) -> String {
        for value in [item.project ?? "", item.name] {
            let label = value.trimmingCharacters(in: .whitespacesAndNewlines)
            if !label.isEmpty && label.range(of: #"\A(?:mercury-)?p-[0-9]{8}-[0-9]{6}(?:-[0-9]+)?\z"#,
                                             options: .regularExpression) == nil {
                return label
            }
        }
        return "Untitled session"
    }

    // One inventory per host. Group by label in O(n) time and space. The tmux
    // number distinguishes duplicates without renumbering when the list reorders.
    var labeled: [(id: String, name: String, signals: [MercurySignal])] {
        let titles = sessions.map(Self.title)
        let groups = Dictionary(grouping: titles, by: { $0.lowercased() })
        return zip(sessions, titles).map { item, title in
            let signals = item.signals ?? []
            guard groups[title.lowercased()]?.count != 1 else { return (item.id, title, signals) }
            let number = item.id.prefix(while: { $0 != ":" }).dropFirst()
            return (item.id, "\(title) · #\(number)", signals)
        }
    }
}

enum RelayEndpoint {
    private static let invalidAddress = RemoteError("Enter a Tailscale device name or HTTPS address.")
    private static let automaticPorts = [8444, 8443]

    // A DNS label is 1–63 ASCII letters, digits or interior hyphens.
    private static func validLabel(_ label: String) -> Bool {
        label.range(of: #"\A[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\z"#,
                    options: .regularExpression) != nil
    }

    private static func parse(_ address: String) throws -> URLComponents {
        let raw = address.contains("://") ? address : "https://" + address
        guard var url = URLComponents(string: raw), url.scheme?.lowercased() == "https",
              let host = url.host?.lowercased(), !host.isEmpty, !raw.contains("%"),
              url.user == nil, url.password == nil, url.fragment == nil, url.query == nil,
              ["", "/"].contains(url.path), (1...65535).contains(url.port ?? 443),
              url.port != nil || !raw.dropFirst("https://".count).contains(":") else { throw invalidAddress }
        url.scheme = "https"
        url.path = ""
        url.host = host
        return url
    }

    private static func qualified(_ host: String) -> Bool {
        let labels = host.components(separatedBy: ".")
        return host.utf8.count <= 253 && host.hasSuffix(".ts.net") &&
            labels.count >= 4 && labels.allSatisfy(validLabel)
    }

    private static func resolveName(_ name: String, saved: Set<String>,
                                    lookup: (String, String?) async -> String?) async throws -> String {
        if qualified(name) { return name }
        guard validLabel(name) else { throw invalidAddress }
        let matches = saved.filter { $0.hasPrefix(name + ".") }
        if matches.count == 1, let match = matches.first { return match }
        let suffixes = Set(saved.compactMap { $0.split(separator: ".", maxSplits: 1).last.map(String.init) })
        let suffix = suffixes.count == 1 ? suffixes.first : nil
        guard let full = await lookup(name, suffix), qualified(full), full.hasPrefix(name + ".") else {
            throw RemoteError("Couldn’t find \(name) with MagicDNS. Check Tailscale or paste the full Serve URL.")
        }
        return full
    }

    // Scan the handful of saved hosts once per add, O(n) time and space. Keep the
    // selected DNS name fixed. Only a bare name can select between the two ports.
    // Explicit ports and complete HTTPS URLs remain pinned, including HTTPS on 443.
    private static func candidates(_ input: String, saved: [String],
                                   lookup: (String, String?) async -> String?) async throws -> [String] {
        let address = input.trimmingCharacters(in: .whitespacesAndNewlines)
        var url = try parse(address)
        guard let name = url.host else { throw invalidAddress }
        let endpoints = saved.compactMap { URLComponents(string: $0) }
        let names = Set(endpoints.compactMap(\.host).filter(qualified))
        let full = try await resolveName(name, saved: names, lookup: lookup)
        url.host = full
        if url.port != nil || (address.contains("://") && name == full) {
            guard let exact = url.string else { throw invalidAddress }
            return [exact]
        }
        let known = endpoints.filter { $0.host == full }
        var ports = automaticPorts
        if known.count == 1, let previous = known.first {
            guard let port = previous.port, ports.contains(port) else {
                url.port = previous.port
                guard let exact = url.string else { throw invalidAddress }
                return [exact]
            }
            if port != ports.first { ports.reverse() }
        }
        return try ports.map { port in
            url.port = port
            guard let endpoint = url.string else { throw invalidAddress }
            return endpoint
        }
    }

    private static func tryAlternate(_ error: Error) -> Bool {
        if error is DecodingError { return true }
        guard let error = error as? URLError else { return false }
        switch error.code {
        case .cannotConnectToHost, .timedOut, .networkConnectionLost, .secureConnectionFailed,
             .serverCertificateUntrusted, .serverCertificateHasUnknownRoot,
             .serverCertificateHasBadDate, .serverCertificateNotYetValid:
            return true
        default:
            return false
        }
    }

    // Only read /v1/sessions during discovery. Never retry commands or authorization failures.
    static func find(_ input: String, saved: [String], lookup: (String, String?) async -> String?,
                     sessions: (String) async throws -> Data) async throws -> String {
        let options = try await candidates(input, saved: saved, lookup: lookup)
        for endpoint in options {
            try Task.checkCancellation()
            do {
                let data = try await sessions(endpoint)
                _ = try JSONDecoder().decode(RelayInventory.self, from: data)
                try Task.checkCancellation()
                return endpoint
            } catch {
                guard tryAlternate(error) else { throw error }
                if options.count == 1 {
                    if error is DecodingError {
                        throw RemoteError("This address did not return a Mercury session list.")
                    }
                    throw error
                }
            }
        }
        throw RemoteError("No verified Mercury relay at \(options.joined(separator: " or ")). Check Tailscale Serve or enter the device name with its port.")
    }
}
