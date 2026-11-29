# Staged for the private repository

Not licensed: all rights reserved, Adventurous Systems Ltd. The licences of the public mekhane
repository do not cover anything in this folder.

On 29 November 2026 the owner decided that iteration 4.4 (the component libraries) and phase 5 (the
owner's scenarios, with the TRACE and Topologic hooks) are developed in a private repository. This
folder holds their material, gathered from the public repository so that it can be moved in one go. It
is laid out as the root of that repository.

| Here | Was in the public repository |
| --- | --- |
| `docs/phase-4-4-libraries.md` | The 4.4 row of `docs/BUILD_PLAN.md` section 10, and the commons and token library bullets of `docs/PLAN.md` |
| `docs/phase-5-scenarios.md` | `docs/BUILD_PLAN.md` section 11, whole |
| `docs/hooks-trace-topologic.md` | `docs/PLAN.md`, "Hooks for TRACE and the Topologic twins" |
| `docs/research/` | `docs/research/`: the TRACE-public and CryptoTwin1 surveys |
| `examples/ifc/` | `examples/ifc/`: the IFC pair for scenario 1 and the script that fetches it |

## Moving it

1. Copy this folder's contents into the root of the private repository and commit them there.
2. Delete `to-private/` here, and its line in `.gitignore`, in one commit.

Moving the files does not remove them from the public repository's history: everything here was
published before it was moved. Removing it from history would mean rewriting a public branch, which
does not reach copies already made [CONFIRM whether that matters].

## What the private work builds on

The public repository keeps the engine and the parts of phase 4 that are engine features: items with
attributes and identity (4.1, done), units and conservation (4.2), components and topology references
(4.3), the `Source` and `Sink` protocols in `mekhane.hooks`, recordings, and the editor. The private
repository depends on the published `mekhane` package (Apache-2.0); building on the editor or the
service (AGPL-3.0-or-later) is open to Adventurous Systems Ltd as the copyright holder.
