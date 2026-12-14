# Handle a request to delete a family's data

A parent can close their own account at the foot of the Children page. Use this when they ask you
by email instead, or when the family has an admin login or is `fam_local` (those can't close in
the app). Closing erases every login in the family, not only the one asking. Run the commands on
the server from `/srv/curriculum`, with the prefix from [Manage accounts](manage-accounts.md).

1. Check the request comes from the email address the account signs in with. Reply to that
   address, not to a different one in the message.
2. If the address only asked for an invite and has no account, remove the request, then stop
   here. Signed in as an admin, find its id with `GET /admin-api/invite-requests` and send
   `DELETE /admin-api/invite-requests/<id>`.
3. See what would go. This prints the family id, how many children it has and every login in it,
   and changes nothing:

   ```bash
   <prefix> python -m auth delete-family <username>
   ```

4. If that is the right family, erase it with the family id it printed:

   ```bash
   <prefix> python -m auth delete-family <username> --yes <family_id>
   ```

   If it lists files it could not remove, delete them by hand.
5. Reply to the parent that it is done.

To remove one child only, the parent removes the child from Edit on the child's page.

What is removed and what is kept: [Deleting a child or a family](../reference/deleting-data.md).
