# Naisey privacy policy

Updated 26 December 2026

This policy covers the Naisey bot run by BNaise (B_Naise#1433) on Fluxer. If someone else hosts a copy, ask that operator how they handle data.

## Commands and server profiles

Naisey receives messages that Fluxer makes available to the bot. It checks the prefix and uses the command text, user and channel IDs, server ID, mentions and attachments as needed to respond. For example, avatar and pet commands can fetch a profile image or an image you attach.

When you use a server profile command, Naisey checks your user ID against the server owner ID from Fluxer. For other members, it checks the current role IDs and permissions for that server. Naisey does not save these permission checks in its database.

If you’re the owner or have the Administrator permission, Naisey sends the requested nickname, bio, avatar or banner to Fluxer for that server. Naisey processes uploaded images in memory. These commands do not create a separate database copy of the text or files.

**Share only what you want others to see.** People who can read the channel can see your command and attachments. The resulting profile can be visible to other people in the server and to Naisey’s panel administrators. Deleting your message does not undo a profile change.

The owner or an administrator can replace a field or restore the global default with `!nickname reset`, `!bio reset`, `!avatar reset` or `!banner reset`. Use your server’s prefix if it differs. Resetting a field does not delete the original message or attachment. Fluxer handles those separately under its [privacy policy](https://fluxer.com/privacy).

## Server controls and chat

Naisey’s panel administrators can view your server’s name, icon, banner, description and the channels available to the bot. They can also change the server’s command prefix.

**Panel chat works only in servers that BNaise, Naisey’s developer, personally owns.** If someone else owns your server, the panel cannot read messages, send messages or reply there, even if BNaise has Administrator permission.

Before each read or send, Naisey compares the server owner’s Fluxer ID with the owner ID of the Naisey application. Chat stays off if either ID is missing or the IDs differ. The same restriction applies to the panel console’s send command. The panel excludes direct messages and age-restricted spaces.

When the panel administrator opens a permitted channel, it can display up to 30 recent messages and refresh them while chat is open. It uses message and user IDs to show names, avatars, text, reply previews, mentions, timestamps and whether a message has attachments. The chat feature does not save a transcript or add message text to the console log.

The administrator can send messages and replies as Naisey where the bot has permission. These appear under Naisey’s account. Fluxer stores them like other channel messages and can notify people about replies and mentions.

## What Naisey keeps

| Data | Purpose and retention |
| --- | --- |
| Server ID and custom prefix | To recognise commands. Changing the prefix replaces the saved value. Removing the bot does not automatically delete this row. |
| Hug records | To recognise a returned hug. A record contains a server ID or DM channel ID, both users’ IDs and a timestamp. A returned hug clears the matching record. A new hug can replace the previous record for that recipient. Records stop counting after one day and are deleted the next time a hug record is written. |
| Bot ID, global status text and presence | To restore Naisey’s status after a restart. A new setting replaces the previous value. |
| Server IDs, names and icon references | To display the server picker in the admin panel. Naisey refreshes this in-memory cache when the list loads and clears it on restart. |
| Server and author IDs, server avatar references and avatar visibility settings | To show chat avatars. Naisey keeps up to 256 entries in memory. Entries expire after at most two minutes and are removed on the next chat history refresh or restart. |
| Operational logs | To diagnose errors. The bot and panel each buffer up to 500 recent log entries in memory. Hosting services may retain separate logs. |

Naisey’s database does not keep a chat transcript. The bot and panel use hosting and database services to operate. Naisey does not sell your data.

## Questions and deletion requests

To request removal of a stored prefix or hug record, or to ask about your data, contact BNaise through the [project repository](https://github.com/BNaise/fluxer_naisey_bot/issues). GitHub issues are public. Ask for a private way to follow up before sharing any IDs, messages or files.
