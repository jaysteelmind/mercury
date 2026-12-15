import Foundation

/// One relay branch URL per click, up to 8192 UTF-8 bytes. Split only the repository
/// prefix and encode the full branch as one query value in O(n) time and space.
/// The browser and Desktop must target the same repository, even for nested branches.
struct GitHubBranch {
    let webURL: URL
    let desktopURL: URL

    init?(_ address: String) {
        guard address.utf8.count <= 8192, let url = URLComponents(string: address),
              url.scheme == "https", url.host == "github.com", url.port == nil,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              let web = url.url else { return nil }

        let path = url.percentEncodedPath.split(separator: "/", maxSplits: 4, omittingEmptySubsequences: false)
        // Only the relay's literal /owner/repository/tree/ prefix may enter the nested URL.
        guard path.count == 5, path[0].isEmpty, path[3] == "tree",
              path[1].range(of: #"^[A-Za-z0-9_-]+$"#, options: .regularExpression) != nil,
              path[2].range(of: #"^[A-Za-z0-9_.-]+$"#, options: .regularExpression) != nil,
              path[2] != ".", path[2] != "..",
              let branch = String(path[4]).removingPercentEncoding, !branch.isEmpty,
              !branch.hasPrefix("-"), !branch.hasPrefix("/"), !branch.hasSuffix("/"),
              !branch.contains(".."), !branch.contains("//"),
              branch.rangeOfCharacter(from: .controlCharacters.union(.whitespacesAndNewlines)) == nil
        else { return nil }

        // Desktop parses form-style queries, where a literal plus would become a space.
        let safe = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~/"))
        guard let encoded = branch.addingPercentEncoding(withAllowedCharacters: safe),
              let desktop = URL(string: "x-github-client://openRepo/https://github.com/\(path[1])/\(path[2])?branch=\(encoded)")
        else { return nil }
        webURL = web
        desktopURL = desktop
    }
}
