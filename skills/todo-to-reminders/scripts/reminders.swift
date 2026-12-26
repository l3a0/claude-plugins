// Creates the lists a plan names in Apple Reminders, and reads them back. It works through EventKit, Apple's library
// for reminders, and it never deletes a list or a reminder.
//
//     swiftc -O reminders.swift -o <run folder>/reminders
//     <run folder>/reminders pages  <run folder>   makes an image of each page of each PDF in files/
//     <run folder>/reminders check  <run folder>   is there access, does the account exist, are the names free
//     <run folder>/reminders create <run folder>   saves each task and step as a flat, open entry, in order
//     <run folder>/reminders finish <run folder>   sets dates, alerts and repeats, then ticks what was done
//     <run folder>/reminders dump   <run folder>   writes back.json for plan.py compare
//
// Two steps sit between create and finish: nesting the steps and pasting the images, which EventKit cannot do. They
// need every entry showing, and Reminders hides a completed task, so nothing is ticked until finish. Dates wait for
// finish too, so a task that is long overdue sends no alert while the lists are being arranged.
import EventKit
import PDFKit

struct Repeat: Codable { let unit: String; let interval: Int; let days: [String] }
struct Step: Codable { let title: String; let done: Bool }
struct Task: Codable {
  let title: String, note: String, priority: Int, done: Bool, due: String?, time: String?, alarm: String?
  let `repeat`: Repeat?, completed: String?, steps: [Step]
}
struct List: Codable { let name: String; let tasks: [Task] }
struct Plan: Codable { let account: String; let lists: [List] }
struct Made: Codable { let id: String; let steps: [String] }
struct MadeList: Codable { let list: String; let tasks: [Made] }

func stop(_ text: String) -> Never { print("stop:", text); exit(1) }

let commands = ["pages", "check", "create", "finish", "dump"]
guard CommandLine.arguments.count == 3, commands.contains(CommandLine.arguments[1]) else {
  stop("usage: reminders \(commands.joined(separator: "|")) <run folder>")
}
let command = CommandLine.arguments[1]
let folder = URL(fileURLWithPath: CommandLine.arguments[2])

// Reminders takes no PDF, so each page becomes an image it does take. This opens no reminder and asks for no access.
func pages() throws {
  let files = folder.appendingPathComponent("files"), run = UUID().uuidString, manager = FileManager.default
  let found = try manager.contentsOfDirectory(at: files, includingPropertiesForKeys: nil)
  let pdfs = found.filter { $0.pathExtension == "pdf" }.sorted { $0.path.localizedStandardCompare($1.path) == .orderedAscending }
  var failed = 0
  for pdf in pdfs {
    let stem = pdf.deletingPathExtension().lastPathComponent, name = pdf.lastPathComponent.debugDescription
    // Images from an earlier run may show another PDF's pages, and the owner may have made some by hand.
    let old = found.filter { $0.lastPathComponent.hasPrefix(stem + "-page-") && $0.pathExtension == "png" }
    if !old.isEmpty {
      let aside = folder.appendingPathComponent("old-pages-\(run)")
      try manager.createDirectory(at: aside, withIntermediateDirectories: true)
      for image in old { try manager.moveItem(at: image, to: aside.appendingPathComponent(image.lastPathComponent)) }
      print("\(name): moved \(old.count) older images to \(aside.lastPathComponent)")
    }
    do {
      // A PDF's images move into files/ only once all are drawn, so a run that stops part way leaves none.
      let drawing = folder.appendingPathComponent("drawing-\(run)")
      try manager.createDirectory(at: drawing, withIntermediateDirectories: false)
      defer { try? manager.removeItem(at: drawing) }
      let count = try drawAll(pdf, into: drawing) { "\(stem)-page-\($0).png" }
      for image in try manager.contentsOfDirectory(at: drawing, includingPropertiesForKeys: nil) {
        try manager.moveItem(at: image, to: files.appendingPathComponent(image.lastPathComponent))
      }
      print("\(name): \(count) pages")
    } catch {
      print("\(name): no images, because \((error as? Unreadable)?.why ?? error.localizedDescription)")
      failed += 1
    }
  }
  if failed > 0 { stop("\(failed) of \(pdfs.count) PDFs gave no images") }
}

struct Unreadable: Error { let why: String }

func drawAll(_ pdf: URL, into drawing: URL, named: (Int) -> String) throws -> Int {
  guard let document = PDFDocument(url: pdf), !document.isLocked, document.pageCount > 0 else {
    throw Unreadable(why: "it needs a password or is damaged")
  }
  if document.pageCount > 200 { throw Unreadable(why: "it has \(document.pageCount) pages, and 200 is the most this makes") }
  for n in 1...document.pageCount {
    // Without the pool, every page drawn stays in memory until the end.
    try autoreleasepool {
      // A missing page shifts the ones after it up, and leaves an empty one at the end, so its number is not known.
      guard let page = document.page(at: n - 1), page.pageRef != nil else {
        throw Unreadable(why: "one of its \(document.pageCount) pages is missing or empty")
      }
      guard let image = draw(page, n, pdf),
        let data = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:])
      else { throw Unreadable(why: "page \(n) of \(document.pageCount) cannot be drawn") }
      try data.write(to: drawing.appendingPathComponent(named(n)))
    }
  }
  return document.pageCount
}

// 200 dots an inch keeps small print readable, and a cap of 25 million dots keeps one huge page from filling memory.
func draw(_ page: PDFPage, _ n: Int, _ pdf: URL) -> CGImage? {
  var size = page.bounds(for: .cropBox).size
  if page.rotation % 180 != 0 { size = CGSize(width: size.height, height: size.width) }
  guard size.width >= 1, size.height >= 1 else { return nil }
  let scale = min(200 / 72, (25_000_000 / (size.width * size.height)).squareRoot())
  if scale < 100 / 72 {
    print("\(pdf.lastPathComponent.debugDescription): page \(n) is so large that its image has \(Int(scale * 72)) dots an inch, so check that it reads")
  }
  guard let context = CGContext(
    data: nil, width: max(1, Int(size.width * scale)), height: max(1, Int(size.height * scale)), bitsPerComponent: 8, bytesPerRow: 0,
    space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
  context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
  context.fill(CGRect(x: 0, y: 0, width: context.width, height: context.height))
  context.scaleBy(x: scale, y: scale)
  page.draw(with: .cropBox, to: context)
  if isBlank(context) { print("\(pdf.lastPathComponent.debugDescription): page \(n) came out blank, so compare it with the PDF") }
  return context.makeImage()
}

// A page with damaged content draws nothing and reports no error. Every dot is the same when the first row's dots all match
// and each row matches the first.
func isBlank(_ context: CGContext) -> Bool {
  guard let dots = context.data else { return false }
  let row = context.width * 4
  return memcmp(dots, dots + 4, row - 4) == 0
    && (1..<context.height).allSatisfy { memcmp(dots, dots + $0 * context.bytesPerRow, row) == 0 }
}

if command == "pages" {
  try pages()
  exit(0)
}

let plan = try JSONDecoder().decode(Plan.self, from: Data(contentsOf: folder.appendingPathComponent("plan.json")))
let idsFile = folder.appendingPathComponent("ids.json")
let store = EKEventStore()

let asked = DispatchSemaphore(value: 0)
var granted = false
store.requestFullAccessToReminders { ok, _ in granted = ok; asked.signal() }
if asked.wait(timeout: .now() + 45) == .timedOut { stop("macOS is still waiting for an answer to its Reminders prompt") }
if !granted { stop("no access. Allow it in System Settings, Privacy & Security, Reminders") }

func account() -> EKSource {
  let named = store.sources.filter { $0.title == plan.account }
  // Only an account that can hold reminders reports a reminder list of its own.
  let usable = named.filter { s in store.calendars(for: .reminder).contains { $0.source.sourceIdentifier == s.sourceIdentifier } }
  if usable.count == 1 { return usable[0] }
  let all = Set(store.calendars(for: .reminder).map { $0.source.title }).sorted().joined(separator: ", ")
  stop("\(usable.count) accounts named \(plan.account) hold reminders. The accounts that do: \(all)")
}

// source.calendars(for:) has returned every account's lists, so compare each list's own source instead.
func taken(_ source: EKSource) -> [String] {
  let names = store.calendars(for: .reminder).filter { $0.source.sourceIdentifier == source.sourceIdentifier }.map { $0.title }
  return plan.lists.map { $0.name }.filter { names.contains($0) }.map { $0.debugDescription }
}

func load() throws -> [String: MadeList] {
  guard FileManager.default.fileExists(atPath: idsFile.path) else { stop("no ids.json, so run create first") }
  return try JSONDecoder().decode([String: MadeList].self, from: Data(contentsOf: idsFile))
}

func reminder(_ id: String, _ title: String) -> EKReminder {
  guard let r = store.calendarItem(withIdentifier: id) as? EKReminder else { stop("\(title.debugDescription): no longer in Reminders") }
  if r.title != title { stop("\(title.debugDescription): Reminders now has \((r.title ?? "").debugDescription) under its id") }
  return r
}

let days = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]
let units: [String: EKRecurrenceFrequency] = ["day": .daily, "week": .weekly, "month": .monthly, "year": .yearly]
let clock = DateFormatter()
clock.locale = Locale(identifier: "en_US_POSIX")
clock.dateFormat = "yyyy-MM-dd HH:mm"
// Reminders accepts only Gregorian due dates, whatever calendar the Mac shows.
let gregorian = Calendar(identifier: .gregorian)

// Built from the text rather than through a moment, because midnight does not exist on some days in some time zones.
func dueParts(_ day: String, _ time: String?) -> DateComponents {
  let d = day.split(separator: "-").compactMap { Int($0) }
  guard d.count == 3 else { stop("cannot read the date \(day)") }
  var parts = DateComponents(year: d[0], month: d[1], day: d[2])
  if let time {
    let t = time.split(separator: ":").compactMap { Int($0) }
    guard t.count == 2 else { stop("cannot read the time \(time)") }
    (parts.hour, parts.minute, parts.calendar, parts.timeZone) = (t[0], t[1], gregorian, TimeZone.current)
  }
  return parts
}

func moment(_ day: String, _ time: String) -> Date {
  guard let d = clock.date(from: "\(day) \(time)") else { stop("cannot read the date \(day) \(time)") }
  return d
}

func check() {
  let source = account()
  let clash = taken(source)
  if !clash.isEmpty { stop("\(plan.account) already has a list named \(clash.joined(separator: ", "))") }
  print("ready: \(plan.account) is there, and no list has a planned name")
}

func create() throws {
  if FileManager.default.fileExists(atPath: idsFile.path) { stop("ids.json exists, so this plan was already created") }
  check()
  let source = account()
  var made: [String: MadeList] = [:]
  for list in plan.lists {
    let calendar = EKCalendar(for: .reminder, eventStore: store)
    calendar.title = list.name
    calendar.source = source
    try store.saveCalendar(calendar, commit: true)
    var tasks: [Made] = []
    // Written after every task, so a run that is stopped part way leaves a record of the list it started.
    func record() throws {
      made[list.name] = MadeList(list: calendar.calendarIdentifier, tasks: tasks)
      try JSONEncoder().encode(made).write(to: idsFile, options: .atomic)
    }
    try record()
    // Commit one at a time, because Reminders shows entries in the order they were committed.
    func add(_ title: String, _ fill: (EKReminder) -> Void = { _ in }) throws -> String {
      let r = EKReminder(eventStore: store)
      r.title = title
      r.calendar = calendar
      fill(r)
      try store.save(r, commit: true)
      return r.calendarItemIdentifier
    }
    for task in list.tasks {
      let id = try add(task.title) { r in
        if !task.note.isEmpty { r.notes = task.note }
        r.priority = task.priority
      }
      var steps: [String] = []
      for step in task.steps { steps.append(try add(step.title)) }
      tasks.append(Made(id: id, steps: steps))
      try record()
    }
    print("\(list.name.debugDescription): \(tasks.reduce(0) { $0 + 1 + $1.steps.count }) entries")
  }
}

func finish() throws {
  let made = try load()
  for list in plan.lists {
    guard let ids = made[list.name], ids.tasks.count == list.tasks.count else { stop("\(list.name.debugDescription): create did not finish") }
    for (task, entry) in zip(list.tasks, ids.tasks) {
      let r = reminder(entry.id, task.title)
      if let due = task.due { r.dueDateComponents = dueParts(due, task.time) }
      r.alarms = task.alarm.map { [EKAlarm(absoluteDate: moment(String($0.prefix(10)), String($0.suffix(5))))] }
      if let again = task.repeat {
        guard let unit = units[again.unit] else { stop("\(task.title.debugDescription): unknown repeat unit \(again.unit)") }
        let on = again.days.compactMap { days.firstIndex(of: $0) }.compactMap { EKWeekday(rawValue: $0 + 1) }
        r.recurrenceRules = [EKRecurrenceRule(
          recurrenceWith: unit, interval: again.interval, daysOfTheWeek: on.isEmpty ? nil : on.map { EKRecurrenceDayOfWeek($0) },
          daysOfTheMonth: nil, monthsOfTheYear: nil, weeksOfTheYear: nil, daysOfTheYear: nil, setPositions: nil, end: nil)]
      }
      // To Do gives the day a task was completed and no time, so noon stands in, for its steps as well.
      let when = task.completed.map { moment($0, "12:00") }
      for (step, id) in zip(task.steps, entry.steps) where step.done {
        let s = reminder(id, step.title)
        s.completionDate = when ?? Date()
        try store.save(s, commit: false)
      }
      if let when { r.completionDate = when }
      try store.save(r, commit: true)
    }
    print("\(list.name.debugDescription): \(list.tasks.count) tasks finished")
  }
}

func dump() throws {
  var out: [String: Any] = [:]
  for (name, ids) in try load() {
    guard let calendar = store.calendar(withIdentifier: ids.list) else { stop("\(name.debugDescription): the list is gone") }
    let read = DispatchSemaphore(value: 0)
    var rows: [[String: Any]] = []
    store.fetchReminders(matching: store.predicateForReminders(in: [calendar])) { found in
      for r in found ?? [] {
        let due = r.dueDateComponents
        let rule = r.recurrenceRules?.first
        let on = (rule?.daysOfTheWeek ?? []).map { days[$0.dayOfTheWeek.rawValue - 1] }
        let week = Array(days[1...]) + [days[0]]
        rows.append([
          "id": r.calendarItemIdentifier, "title": r.title ?? "", "note": r.notes ?? "", "priority": r.priority,
          "done": r.isCompleted,
          "due": due.map { String(format: "%04d-%02d-%02d", $0.year ?? 0, $0.month ?? 0, $0.day ?? 0) } ?? NSNull(),
          "time": due?.hour == nil ? NSNull() : String(format: "%02d:%02d", due!.hour!, due!.minute ?? 0),
          "alarm": r.alarms?.first?.absoluteDate.map { clock.string(from: $0) } ?? NSNull(),
          "completed": r.completionDate.map { String(clock.string(from: $0).prefix(10)) } ?? NSNull(),
          "repeat": rule.map { rule -> Any in
            ["unit": units.first { $0.value == rule.frequency }!.key, "interval": rule.interval,
             "days": week.filter { on.contains($0) }]
          } ?? NSNull(),
        ] as [String: Any])
      }
      read.signal()
    }
    read.wait()
    out[name] = ["account": calendar.source.title, "reminders": rows]
    print("\(name.debugDescription): \(rows.count) entries read")
  }
  try JSONSerialization.data(withJSONObject: out).write(to: folder.appendingPathComponent("back.json"))
}

switch command {
case "check": check()
case "create": try create()
case "finish": try finish()
default: try dump()
}
