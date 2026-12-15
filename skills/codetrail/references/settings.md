# Narrow-screen settings

`build_trail.py` copies this table into `trail.code-workspace` as its `settings`. It is the
only place the values live: change a row here and rebuild. Each value is JSON. Tested on a
Galaxy Z Fold 8 (704×933 unfolded portrait, 933×704 landscape CSS pixels).

| Setting | Value | Why |
|---|---|---|
| `chat.disableAIFeatures` | `true` | The chat panel and its prompts take space and do nothing on a remote editor. |
| `workbench.secondarySideBar.defaultVisibility` | `"hidden"` | A second side bar leaves too little width for the code. |
| `workbench.startupEditor` | `"none"` | The Welcome tab hides the first file. |
| `workbench.activityBar.location` | `"top"` | A side activity bar costs 48 px of width; a top one costs height, which a tall screen has. |
| `editor.minimap.enabled` | `false` | The minimap takes about 80 px beside every file. |
| `editor.wordWrap` | `"on"` | Long lines scroll sideways on a narrow screen; wrapped, they stay readable. |
| `editor.stickyScroll.enabled` | `false` | Sticky headers cover several lines of a short window. |
| `comments.openView` | `"never"` | CodeTour notes are comments; the Comments panel opening on every step covers the code. |
