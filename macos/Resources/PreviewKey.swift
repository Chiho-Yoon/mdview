// Local builds only. Public releases use Sparkle's separate Keychain account.
import CryptoKit
import Foundation

umask(0o077)
let path = URL(fileURLWithPath:CommandLine.arguments[1])
let key:Curve25519.Signing.PrivateKey
if FileManager.default.fileExists(atPath:path.path) {
    let attrs = try FileManager.default.attributesOfItem(atPath:path.path)
    guard attrs[.type] as? FileAttributeType == .typeRegular,
          let mode = attrs[.posixPermissions] as? Int, mode & 0o077 == 0,
          let bytes = Data(base64Encoded:try Data(contentsOf:path)) else {
        throw CocoaError(.fileReadNoPermission)
    }
    key = try Curve25519.Signing.PrivateKey(rawRepresentation:bytes)
} else {
    key = Curve25519.Signing.PrivateKey()
    try key.rawRepresentation.base64EncodedData().write(to:path,options:.withoutOverwriting)
}
print(key.publicKey.rawRepresentation.base64EncodedString())
