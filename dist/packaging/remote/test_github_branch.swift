import Foundation

@main
enum GitHubBranchTests {
    static func main() {
        let base = "https://github.com/example-org/project.v2"
        let prefix = base + "/tree/"
        let longest = String(repeating: "a", count: 8192 - prefix.utf8.count)
        for branch in ["main", "feature/test", "a+b&pr=99", "fix/#1", "feat/é", "100%", longest] {
            guard let encoded = branch.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed),
                  let result = GitHubBranch(prefix + encoded),
                  let link = URLComponents(url: result.desktopURL, resolvingAgainstBaseURL: false)
            else { preconditionFailure("Expected a valid branch") }
            precondition(result.webURL.absoluteString == prefix + encoded)
            precondition(link.scheme == "x-github-client" && link.host?.lowercased() == "openrepo")
            precondition(link.path == "/" + base && link.fragment == nil)
            precondition(link.queryItems == [URLQueryItem(name: "branch", value: branch)])
            precondition(link.percentEncodedQuery?.contains("+") == false)
        }

        for invalid in ["", base, prefix, prefix + longest + "a", prefix + "a%0Ab", prefix + "a?pr=1",
                        prefix + "main#part", prefix + "../private", prefix + "-option", prefix + "a//b",
                        "https://github.com.evil.example/o/r/tree/b", "https://joe@github.com/o/r/tree/b",
                        "https://github.com/o/../tree/b", "https://github.com/o/b%2Fr/tree/b",
                        "https://github.com:8080/o/r/tree/b", "https://git+hub.com/o/r/tree/b",
                        "file:///o/r/tree/b", "https://github.com/o!/r/tree/b", "http://github.com/o/r/tree/b"] {
            precondition(GitHubBranch(invalid) == nil, "Unexpectedly accepted a non-branch link")
        }
        print("GitHub branch links and Desktop query encoding passed")
    }
}
