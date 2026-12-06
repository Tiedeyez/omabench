import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Omabench in the bar: how many decisions are waiting on you, across every
// project. Left-click opens the inbox in your browser (starting Omabench if it
// is not running); right-click lists what is waiting.
//
// It talks to Omabench only by running this plugin's own `bin/omabench` with a
// fixed argument list, never through a shell: `badge --json` once a minute,
// `inbox --json` while the list is open, and `open --start --to inbox` on a
// click. It reads at most 256 KiB of a reply, gives a command ten seconds, and
// writes no files itself.
BarWidget {
  id: root
  moduleName: "tiedeyez.omabench"

  readonly property string cli: decodeURIComponent(
    Qt.resolvedUrl("../bin/omabench").toString().replace(/^file:\/\//, ""))
  readonly property int maxReply: 262144

  property int asks: 0
  property int overdue: 0
  property bool ok: false
  property bool checked: false
  property string problem: ""
  property var waiting: []
  property bool popupOpen: false

  readonly property bool showOverdue: setting("showOverdue", false) === true
  readonly property int count: asks + (showOverdue ? overdue : 0)

  function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s") }

  readonly property string summary: {
    if (!checked) return "Omabench"
    if (!ok) return "Omabench: " + (problem || "not available")
    var s = asks === 0 ? "Nothing is waiting on you" : plural(asks, "decision") + " waiting on you"
    if (overdue > 0) s += " · " + plural(overdue, "overdue task")
    return s
  }

  function run(proc, args) {
    if (proc.running) return
    proc.buffer = ""
    proc.overflow = false
    proc.command = [root.cli].concat(args)
    proc.running = true
  }

  function openInbox() {
    popupOpen = false
    Quickshell.execDetached([root.cli, "open", "--start", "--to", "inbox"])
    refreshSoon.restart()
  }

  component Reader: Process {
    id: p
    property string buffer: ""
    property bool overflow: false
    stdout: SplitParser {
      onRead: function(data) {
        if (p.overflow) return
        if (p.buffer.length + data.length + 1 > root.maxReply) { p.overflow = true; p.signal(15); return }
        p.buffer += data + "\n"
      }
    }
  }

  Reader {
    id: badgeProc
    onExited: function(code) {
      badgeDeadline.stop()
      root.checked = true
      try {
        if (code !== 0 || overflow) throw new Error("no reply")
        var b = JSON.parse(buffer)
        root.asks = Math.max(0, Number(b.asks) || 0)
        root.overdue = Math.max(0, Number(b.overdue_tasks) || 0)
        root.ok = true
        root.problem = ""
      } catch (e) {
        root.ok = false
        root.problem = code === 127 ? "python3 not found" : "could not read the database"
      }
    }
  }

  Reader {
    id: listProc
    onExited: function(code) {
      try {
        var rows = (code === 0 && !overflow) ? JSON.parse(buffer) : []
        root.waiting = Array.isArray(rows) ? rows.slice(0, 8) : []
      } catch (e) { root.waiting = [] }
    }
  }

  Timer { id: badgeDeadline; interval: 10000; onTriggered: if (badgeProc.running) badgeProc.signal(9) }

  Timer {
    interval: 60000
    running: true
    repeat: true
    triggeredOnStart: true
    onTriggered: { root.run(badgeProc, ["badge", "--json"]); badgeDeadline.restart() }
  }

  Timer { id: refreshSoon; interval: 4000; onTriggered: root.run(badgeProc, ["badge", "--json"]) }

  onPopupOpenChanged: if (popupOpen) { run(listProc, ["inbox", "--json"]); run(badgeProc, ["badge", "--json"]) }

  visible: true
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{f0687}"   // nf-md-inbox
    labelText: root.count > 0 && !vertical ? String(root.count) : ""
    fixedWidth: vertical || labelText === "" ? (vertical ? -1 : slotSize)
      : Math.ceil(canvasSize + labelMetrics.advanceWidth + Style.space(4) + Style.spacing.controlPaddingX * 2)
    dimmed: !root.ok || root.count === 0
    tooltipText: root.summary
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.popupOpen = !root.popupOpen
      else root.openInbox()
    }
  }

  TextMetrics {
    id: labelMetrics
    font.family: button.fontFamily
    font.pixelSize: button.fontSize
    text: button.labelText
  }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(360))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      anchors.fill: parent
      spacing: Style.space(8)

      Text {
        textFormat: Text.PlainText
        text: root.summary
        color: root.bar ? root.bar.foreground : Commons.Color.foreground
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
        wrapMode: Text.Wrap
        width: parent.width
      }

      Repeater {
        model: root.waiting
        delegate: Button {
          required property var modelData
          width: column.width
          leftAlign: true
          text: {
            var t = (modelData.project_key || "") + " · " + (modelData.summary || "")
            return t.length > 60 ? t.slice(0, 59) + "…" : t
          }
          tooltipText: modelData.summary || ""
          onClicked: root.openInbox()
        }
      }

      Text {
        textFormat: Text.PlainText
        visible: !root.ok && root.checked
        text: "Omabench needs Python 3.11 or newer. See the plugin's README."
        color: Qt.darker(root.bar ? root.bar.foreground : Commons.Color.foreground, 1.3)
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Style.font.bodySmall
        wrapMode: Text.Wrap
        width: parent.width
      }

      Button {
        text: root.asks > 0 ? "Open the inbox" : "Open Omabench"
        bordered: true
        onClicked: root.openInbox()
      }
    }
  }
}
