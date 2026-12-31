# What's new

The bigger news about edablo. Every change, small fixes too, is in the [Changelog](../CHANGELOG.md).

**Want updates?** On [GitHub](https://github.com/edablo/edablo) choose **Watch > Custom > Releases**, and GitHub sends you an e-mail about every new version. Or follow us on [YouTube](https://www.youtube.com/@edablo-app).

## edablo 2.0

**Version 2.0.0 · 2026-12-31**

A button is now a permission of its own: whoever may press it may do all that it does, also when a field is locked for their role. You lock Status for Stores, give them the button **Picked**, and they can set that one value and nothing else: [Buttons](../docs/manual/en/designer/buttons.md#who-may-press-may-do-all-that-the-button-does).

**Look at your buttons before you update.** This is why the number is 2.0: some people can do more than before, and some less. The [Changelog](../CHANGELOG.md) begins with a short list of what to check, and one command lists every button that opens a locked field.

A public link can have a password. Visitors type it before they see the form.

The button field of Baserow works in tables and on record cards. edablo also works with Baserow 3 now, and on such a server a step of an automation can be tried again when it fails.

Large tables answer the mouse faster, and the preview of a phone or tablet has its own button to leave it.

This version comes out as a beta first. If you run edablo on your own server and want to try it early: [Try a beta](https://github.com/edablo/edablo/blob/main/selfhosted/README.md#try-a-beta).

## edablo 1.4

**Version 1.4.0 · 2026-12-29**

If you run edablo on your own server, updating is one command now: `./update.sh`. It backs up, checks the new version, starts it and tells you when it runs. Coming from 1.3.0 or older, paste the one line from [the self-hosted guide](https://github.com/edablo/edablo/blob/main/selfhosted/README.md#6-update) once.

File fields can have their own size limits: one for each file and one for all files of a record together.

The rest of this version is security and stability. We checked edablo with a second, independent tool and went through everything it rated as important or medium. Roles see even more exactly what they should, public forms and sign-in have firmer limits, and one heavy request no longer slows down everybody else. Please update: [Changelog](../CHANGELOG.md).

## edablo 1.3

**Version 1.3.0 · 2026-12-28**

Four templates come as complete small applications with sample data: Service and repairs, Warehouse and trade, Construction and installation, Agency and projects. You can click through each of them in the [demo](https://edablo.com/demo/) without signing in.

The quick actions of lists, galleries, boards and trees can stay on every card as buttons, on a phone too.

We also went through the whole code twice, looking for security gaps, and closed what we found. If you run edablo on your own server, please update: [Changelog](../CHANGELOG.md).

## edablo 1.2

**Version 1.2.0 · 2026-12-28**

You say in your own words what the text on a record card should say, and AI writes it with the fields, the conditions and the functions. You see the result for the record you have open before anything changes, and you accept it or discard it. AI also changes a text that is already there and explains what a text shows: [Let AI write the text](../docs/manual/en/record-card/text.md#let-ai-write-the-text).

[film:text-ai]

Restoring a copy of your company is three numbered steps now: the copy, the key file, then Check and continue. A wrong kind of file is named at once, and nothing you have is overwritten: [My copy](../docs/manual/en/administration/my-copy.md).

[film:my-copy]

You can start edablo on your own server without a terminal, in two steps in the browser: [Your own server, without a terminal](../docs/manual/en/own-server.md).

Installing is safer. The installer works with `sudo` and puts nobody into the group `docker`, the images are signed, your start password is never written down in clear text, and backups offer to encrypt themselves: [Check what you install](../docs/manual/en/check-what-you-install.md).

The panel also opens faster: the first load is about half as large.

## edablo 1.1

**Version 1.1.0 · 2026-12-27**

A bad import deleted rows or changed prices? On your own server you can now open the data as it was last night, or at any minute of the last days, next to today's data. edablo shows what was lost and what changed, and you bring back only the rows you pick. Every restore has its Undo.

It is off until you switch it on, because the copies need disk space. You choose between a copy every night and any minute: [Snapshots and Recovery](../docs/manual/en/administration/snapshots.md).

[film:recovery]

## edablo 1.0

**Version 1.0.0 · 2026-12-27**

The first release you can run on your own server. Keep your data in tables and design the pages your team works on in the browser, without programming. One command installs it, and scripts for backup and restore are included.

While you design a page, you can see it in the size of a phone or tablet, upright or turned: [Preview on a phone or tablet](../docs/manual/en/designer/device-preview.md).

Your copy of the company now holds the automations too, without the keys and secret addresses edablo recognises in them. Put back on another server, they come in switched off, and the report says what to fill in for each one: [Automations after a move](../docs/manual/en/administration/my-copy.md#automations-after-a-move).

[film:overview]
