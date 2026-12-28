import Foundation

/// Only UI strings are keys. Names and messages supplied by users stay literal.
@MainActor
enum Interface {
    static var language = ""
    static let korean: [String:String] = {
        let url = Backend.resources.appendingPathComponent("frontend/locale/ko.json")
        guard let data = try? Data(contentsOf:url),
              let strings = try? JSONDecoder().decode([String:String].self,from:data) else { return [:] }
        return strings
    }()
}

@MainActor
func L(_ key:String, _ values:String...) -> String {
    let template = Interface.language == "ko" ? Interface.korean[key] ?? key : key
    guard !values.isEmpty else { return template }
    // Insert values once, even when a file name itself contains a placeholder.
    var result = ""
    var remainder = template[...]
    while let match = remainder.firstRange(of:"{"), let end = remainder[match.upperBound...].firstIndex(of:"}") {
        result += remainder[..<match.lowerBound]
        if let i = Int(remainder[match.upperBound..<end]), values.indices.contains(i) {
            result += values[i]
        } else { result += remainder[match.lowerBound...end] }
        remainder = remainder[remainder.index(after:end)...]
    }
    return result + remainder
}

extension Model {
    func chooseLanguage(_ code: String) async throws {
        _ = try await Backend.call("configure", ["values":["language":code]])
        try await refresh()
    }

    func completeSetup() async throws {
        if !setupComplete {
            _ = try await Backend.call("configure",["values":["setupComplete":true]])
            setupComplete = true
        }
    }
}
