import Foundation
import Security

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

guard CommandLine.arguments.count == 2,
      !CommandLine.arguments[1].hasPrefix("-") else {
    fail("Usage: swift ops/backup-config-macos.swift <ssh-target>")
}
let target = CommandLine.arguments[1]
let files = [
    "opt/nutrium/.env", "opt/nutrium/compose.yaml",
    "opt/nutrium/compose.override.yaml", "opt/nutrium/ops/backup.sh",
    "var/lib/nutrium/backup.env", "var/lib/nutrium/keys/recovery.agekey",
    "etc/nutrium-https/Caddyfile", "etc/systemd/system/nutrium-https.service",
    "etc/systemd/system/nutrium-backup.service", "etc/systemd/system/nutrium-backup.timer",
]
let ssh = Process()
let output = Pipe()
ssh.executableURL = URL(fileURLWithPath: "/usr/bin/ssh")
ssh.arguments = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                 "-o", "ConnectTimeout=10", target,
                 "tar -C / -czf - " + files.joined(separator: " ")]
ssh.standardOutput = output
do { try ssh.run() } catch { fail("Unable to start SSH: \(error)") }
let archive = output.fileHandleForReading.readDataToEndOfFile()
ssh.waitUntilExit()
guard ssh.terminationStatus == 0, !archive.isEmpty else {
    fail("Configuration backup failed; existing Keychain item was not changed.")
}

let query: [String: Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: "Nutrium recovery configuration",
    kSecAttrAccount as String: target,
]
let value = Data(archive.base64EncodedString().utf8)
var item = query
item[kSecValueData as String] = value
var status = SecItemAdd(item as CFDictionary, nil)
if status == errSecDuplicateItem {
    status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: value] as CFDictionary)
}
guard status == errSecSuccess else { fail("Keychain write failed (\(status)).") }
var lookup = query
lookup[kSecReturnData as String] = true
var saved: CFTypeRef?
status = SecItemCopyMatching(lookup as CFDictionary, &saved)
guard status == errSecSuccess, (saved as? Data) == value else {
    fail("Keychain read-back verification failed (\(status)).")
}
print("Configuration backup saved and verified in the macOS Keychain (\(archive.count) archive bytes).")
