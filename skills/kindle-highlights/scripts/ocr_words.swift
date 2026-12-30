import Foundation
import Vision
import AppKit

// Usage: ocr_words <image.png>  — JSON lines: one object per text line with normalized (top-left origin) box + per-word boxes.
//        ocr_words --batch      — reads one JSON job per line from standard input, such as
//                                 {"image": "a.png", "revision": 3, "fast": false}, and prints one JSON
//                                 object per job, in order: {"lines": [...]}, or {"error": "..."} when Vision failed.
//
// A batch is one process on purpose. Vision fails now and then with an e5rtError in a process that has just started, and a
// second try in the same process works, so each job gets four tries before its error is printed.
struct W: Codable { let t: String; let x0: Double; let x1: Double; let y0: Double; let y1: Double }
struct L: Codable { let text: String; let x0: Double; let x1: Double; let y0: Double; let y1: Double; let conf: Double; let words: [W] }
struct Job: Codable { let image: String; let revision: Int?; let fast: Bool? }
struct Answer: Codable { var lines: [L]? = nil; var error: String? = nil }

func load(_ path: String) -> CGImage? {
    guard let img = NSImage(contentsOfFile: path), let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) else { return nil }
    return rep.cgImage
}

func read(_ cg: CGImage, revision: Int?, fast: Bool) throws -> [L] {
    let request = VNRecognizeTextRequest()
    if let r = revision { request.revision = r }
    request.recognitionLevel = fast ? .fast : .accurate
    request.usesLanguageCorrection = false
    request.recognitionLanguages = ["en-US"]
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try handler.perform([request])
    var lines: [L] = []
    for obs in request.results ?? [] {
        guard let cand = obs.topCandidates(1).first else { continue }
        let s = cand.string
        let b = obs.boundingBox
        var words: [W] = []
        // split on spaces, keeping ranges
        var idx = s.startIndex
        while idx < s.endIndex {
            while idx < s.endIndex && s[idx] == " " { idx = s.index(after: idx) }
            if idx >= s.endIndex { break }
            var j = idx
            while j < s.endIndex && s[j] != " " { j = s.index(after: j) }
            let r = idx..<j
            if let wb = try? cand.boundingBox(for: r) {
                let bb = wb.boundingBox
                words.append(W(t: String(s[r]), x0: bb.minX, x1: bb.maxX, y0: 1.0 - bb.maxY, y1: 1.0 - bb.minY))
            } else {
                words.append(W(t: String(s[r]), x0: -1, x1: -1, y0: -1, y1: -1))
            }
            idx = j
        }
        lines.append(L(text: s, x0: b.minX, x1: b.maxX, y0: 1.0 - b.maxY, y1: 1.0 - b.minY, conf: Double(cand.confidence), words: words))
    }
    lines.sort { a, b in if abs(a.y0 - b.y0) > 0.006 { return a.y0 < b.y0 }; return a.x0 < b.x0 }
    return lines
}

func fail(_ message: String) -> Never { FileHandle.standardError.write((message + "\n").data(using: .utf8)!); exit(1) }

let enc = JSONEncoder()
guard CommandLine.arguments.count >= 2 else { fail("usage: ocr_words <image.png> | --batch") }
if CommandLine.arguments[1] == "--batch" {
    while let line = readLine() {
        autoreleasepool {
            var answer = Answer()
            if let job = try? JSONDecoder().decode(Job.self, from: Data(line.utf8)), let cg = load(job.image) {
                for attempt in 1...4 {
                    do {
                        answer = Answer(lines: try read(cg, revision: job.revision, fast: job.fast ?? false))
                        break
                    } catch {
                        answer = Answer(error: "\(error)")
                        Thread.sleep(forTimeInterval: 0.5 * Double(attempt))
                    }
                }
            } else {
                answer = Answer(error: "cannot read the job or its image")
            }
            print(String(data: try! enc.encode(answer), encoding: .utf8)!)
            fflush(stdout)
        }
    }
} else {
    guard let cg = load(CommandLine.arguments[1]) else { fail("cannot load image") }
    for l in try read(cg, revision: nil, fast: false) {
        if let d = try? enc.encode(l), let s = String(data: d, encoding: .utf8) { print(s) }
    }
}
