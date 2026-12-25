# Security

Please report a security problem privately: on the GitHub page of this repository choose **Security**, then **Report a vulnerability**. Do not open a public issue for it.

Useful to include: the version (top of `CHANGELOG.md`), what you did, what happened, and what you expected. Leave out unpublished manuscript text.

Only the newest version receives fixes.

A manuscript is untrusted input: a file can contain text that tries to give an AI model instructions. The blind reads have no shell and no network tools. They can read, search and write only in their own copy of the package: Claude Code refuses paths outside it, and a read whose log shows one is thrown away. This rests on the permission system of Claude Code, not on a separate sandbox. The session in which you use the skill has the permissions that you gave it. If you find a way around that, it is a security problem we want to know about.
