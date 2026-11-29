# Contributing to mekhane

mekhane is licensed in parts (`NOTICE`): the engine under Apache-2.0; the editor and the service under
AGPL-3.0-or-later, or a commercial licence from Adventurous Systems Ltd (`COMMERCIAL.md`); and the
documentation under CC BY 4.0. Adventurous Systems Ltd also builds commercial products and services on
mekhane, so every contribution must come with clear provenance and with permission to relicense; without
that, the commercial licence could not include it. Two things are required for a change to be merged: a
**DCO sign-off** on each commit, and a one-time **CLA** acceptance.

## 1. Developer Certificate of Origin (per commit)

Sign every commit with `git commit -s`, which appends:

```
Signed-off-by: Your Name <your.email@example.com>
```

By doing that you certify the Developer Certificate of Origin 1.1:

> By making a contribution to this project, I certify that:
>
> (a) The contribution was created in whole or in part by me and I have the right to submit it under
> the open source license indicated in the file; or
>
> (b) The contribution is based upon previous work that, to the best of my knowledge, is covered under
> an appropriate open source license and I have the right under that license to submit that work with
> modifications, whether created in whole or in part by me, under the same open source license (unless
> I am permitted to submit under a different license), as indicated in the file; or
>
> (c) The contribution was provided directly to me by some other person who certified (a), (b) or (c)
> and I have not modified it.
>
> (d) I understand and agree that this project and the contribution are public and that a record of the
> contribution (including all personal information I submit with it, including my sign-off) is maintained
> indefinitely and may be redistributed consistent with this project or the open source license(s) involved.

Use your real name and a reachable email address.

## 2. Contributor License Agreement (once per contributor)

Open a pull request that adds a line to `CONTRIBUTORS.md`:

```
Your Name <your.email@example.com> — CLA accepted YYYY-MM-DD
```

By adding that line you agree that, for every contribution you make to mekhane, in any part of it:

1. **You keep your copyright.** You grant Adventurous Systems Ltd a perpetual, worldwide, non-exclusive,
   royalty-free, irrevocable licence to use, reproduce, modify, prepare derivative works of, publicly
   display, sublicense and distribute your contribution.
2. **You allow relicensing.** You grant Adventurous Systems Ltd the right to license your contribution under
   other terms, including proprietary and commercial terms, and to include it in commercial products and
   hosted services.
3. **You grant patent rights** on the same terms as Apache-2.0 section 3, for any patent claims you can
   licence that your contribution necessarily infringes.
4. **You have the right to contribute.** The work is yours to give. If your employer or institution holds
   rights in it, you have their permission, or they sign on your behalf.
5. **No warranty.** The contribution is provided as is, without warranties of any kind.

If you cannot agree to point 2, say so in the pull request. The change can still be discussed, but it
cannot be merged.

## 3. Third-party code and dependencies

- **Do not paste code from another project** unless its licence permits it and you say where it came from.
  Apache-2.0, MIT, BSD and ISC are fine with attribution in `NOTICE`. GPL, AGPL and LGPL code must not be
  copied into this repository, not even into the AGPL editor or service, because Adventurous Systems Ltd
  could not then offer them under a commercial licence. Code from `vrozen/MM-AiR` (EPL-1.0) and from
  machinations.io is excluded altogether (`CLAUDE.md`).
- **Dependencies.** Add every new runtime dependency and its licence to `NOTICE`. A copyleft dependency
  needs the owner's agreement first; radCAD (GPL-3.0) stays confined to its own adapter.
- **Put code where its licence belongs.** Anything the engine needs goes in `src/mekhane` (Apache-2.0),
  never in `web/` or `service/`, so the engine stays usable on its own terms.
- **Generated code.** State in the pull request if a change was written with an AI assistant, and review
  it as your own work; the sign-off covers it either way.

## 4. Working agreements

Read `CLAUDE.md` (the standing rules: semantics first, conformance cases derived by hand, determinism,
British English), then `docs/PLAN.md` and `docs/semantics.md`. A change is ready when every check listed
under "Tooling" in `CLAUDE.md` passes.

This file is not legal advice; the CLA wording deserves a lawyer's review before the project takes
outside contributions.
