# Community hardware models

`hardware-models.json` is built from the reports that administrators of ImageSrv servers open, of their own free will, in the
Discussions category **hardware-reports**. It holds a disk model and how fast servers measured it: the median MB/s, how many
servers reported it, and how many measurements stand behind that. Nothing else: no serial numbers, no MAC or IP addresses,
no computer names.

A workflow (`.github/workflows/community-hardware-models.yml`) rebuilds it daily and opens a pull request when it changed.
A server reads it when its administrator uploads the file, or, if the administrator turned `learn_from_community` on (it is off
by default), once a day from this address. It is prior knowledge only: a server's own measurement of the same model always wins.

The format is described in `docs/architecture/interfaces.md` (the section on learning from other servers).
