import Foundation

@main
struct RelayEndpointTests {
    static let full = "mercury1.example.ts.net"
    static let standard = "https://\(full):8444"
    static let alternate = "https://\(full):8443"
    static let inventory = Data(#"{"sessions":[{"id":"$1:1:launch","name":"test"}]}"#.utf8)
    static let empty = Data(#"{"sessions":[]}"#.utf8)

    static func main() async throws {
        let rows = [
            RelayInventory.Item(id: "$3:10:test", name: "mercury-p-20260101-111111", project: " Research "),
            RelayInventory.Item(id: "$7:11:test", name: "mercury-beta", project: "research"),
            RelayInventory.Item(id: "$8:12:test", name: "mercury-notes", project: "  "),
            RelayInventory.Item(id: "$9:13:test", name: "mercury-p-20260101-123456-2", project: nil),
            RelayInventory.Item(id: "$10:14:test", name: "mercury-p-20260101-123456-extra", project: nil)
        ]
        let notice = #"{"sessions":[{"id":"one","name":"Work","signals":[{"id":"event","role":"codex","level":"ALERT","text":"Pick a branch."}]}]}"#
        let sample = try JSONDecoder().decode(RelayInventory.self, from: Data(notice.utf8))
        precondition(sample.labeled.first?.signals.first?.title == "ALERT · Codex")
        let labels = RelayInventory(sessions: rows).labeled
        precondition(labels.allSatisfy { $0.signals.isEmpty })
        precondition(labels.map { $0.id } == rows.map { $0.id })
        precondition(labels.map { $0.name } == ["Research · #3", "research · #7", "mercury-notes",
                                                 "Untitled session", "mercury-p-20260101-123456-extra"])
        let reversed = RelayInventory(sessions: Array(rows.reversed())).labeled
        precondition(labels.map { $0.name } == reversed.reversed().map { $0.name })
        precondition(RelayInventory(sessions: []).labeled.isEmpty)
        let resolve: (String, String?) async -> String? = { name, _ in "\(name).example.ts.net" }
        let noDNS: (String, String?) async -> String? = { _, _ in fatalError("Unexpected DNS lookup") }
        for name in ["mercury2", "mercury3", "spark1"] {
            let expected = "https://\(name).example.ts.net:8444"
            let found = try await RelayEndpoint.find(name, saved: [alternate], lookup: { host, suffix in
                precondition(host == name && suffix == "example.ts.net")
                return "\(host).example.ts.net"
            }) { endpoint in
                precondition(endpoint == expected)
                return empty
            }
            precondition(found == expected)
        }

        for code in [URLError.Code.secureConnectionFailed, .serverCertificateUntrusted,
                     .serverCertificateHasUnknownRoot, .cannotConnectToHost, .timedOut] {
            var requests = [String]()
            let found = try await RelayEndpoint.find(" Mercury1\n", saved: [], lookup: resolve) { endpoint in
                requests.append(endpoint)
                if endpoint == standard { throw URLError(code) }
                return inventory
            }
            precondition(found == alternate && requests == [standard, alternate])
        }
        for input in ["mercury1", full, "mercury1:8443", alternate + "/"] {
            let saved = try await RelayEndpoint.find(input, saved: [alternate], lookup: noDNS) { endpoint in
                precondition(endpoint == alternate)
                return inventory
            }
            precondition(saved == alternate)
        }

        let site = "https://\(full)"
        for exact in [site, site + ":1", site + ":65535", site + ":9999"] {
            let saved = try await RelayEndpoint.find("mercury1", saved: [exact], lookup: noDNS) { _ in empty }
            precondition(saved == exact)
        }
        for (input, expected) in [(standard, standard), ("mercury1:8444", standard), (site, site)] {
            var calls = [String]()
            do {
                _ = try await RelayEndpoint.find(input, saved: [alternate], lookup: noDNS) { endpoint in
                    calls.append(endpoint)
                    throw URLError(.serverCertificateUntrusted)
                }
                fatalError("Accepted invalid TLS")
            } catch let error as URLError {
                precondition(error.code == .serverCertificateUntrusted && calls == [expected])
            }
        }
        for invalid in ["", "http://\(full)", "foo.bar", "bad_name", "-bad", "abc-", "a@\(full)",
                        "host:0", "host:65536", "host:", "host/path", "host?a=b", "host#fragment",
                        "a..ts.net", "bad%2Flabel", String(repeating: "x", count: 64)] {
            do {
                _ = try await RelayEndpoint.find(invalid, saved: [], lookup: noDNS) { _ in fatalError() }
                fatalError("Accepted \(invalid)")
            } catch is RemoteError {}
        }
        for answer in [nil, "other.example.ts.net", "mercury1.example.org"] as [String?] {
            do {
                _ = try await RelayEndpoint.find("mercury1", saved: [], lookup: { _, _ in answer }) { _ in fatalError() }
                fatalError("Accepted unrelated DNS name")
            } catch is RemoteError {}
        }
        for error in [RemoteError("Denied"), URLError(.cancelled), URLError(.notConnectedToInternet),
                      CancellationError()] as [Error] {
            var calls = [String]()
            do {
                _ = try await RelayEndpoint.find("mercury1", saved: [], lookup: resolve) { endpoint in
                    calls.append(endpoint)
                    throw error
                }
                fatalError("Accepted failed request")
            } catch {
                precondition(calls == [standard])
            }
        }
        for body in ["<html>", "{}", #"{"sessions":[{}]}"#] {
            var calls = [String]()
            do {
                _ = try await RelayEndpoint.find(full, saved: [], lookup: noDNS) { endpoint in
                    calls.append(endpoint)
                    return Data(body.utf8)
                }
                fatalError("Accepted invalid inventory")
            } catch is RemoteError {
                precondition(calls == [standard, alternate])
            }
        }
        print("Relay host discovery passed")
    }
}
