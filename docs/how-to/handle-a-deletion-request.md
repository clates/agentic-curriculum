# Handle a request to delete a family's data

A parent can close their own account at the foot of the Children page. Use this when they ask you
by email instead, or when the account belongs to an admin. Run the commands on the server from
`/srv/curriculum`, with the prefix from [Manage accounts](manage-accounts.md).

1. Check the request comes from the email address the account signs in with. Reply to that
   address, not to a different one in the message.
2. See what would go. This prints the family id, how many children it has and every login in it,
   and changes nothing:

   ```bash
   <prefix> python -m auth delete-family <username>
   ```

3. If that is the right family, erase it:

   ```bash
   <prefix> python -m auth delete-family <username> --yes
   ```

   If it lists files it could not remove, remove them by hand.
4. Reply to the parent that it is done.

To remove one child only, the parent removes the child from Edit on the child's page.

What is removed and what is kept: [Deleting a child or a family](../reference/deleting-data.md).
