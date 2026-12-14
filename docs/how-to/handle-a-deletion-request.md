# Handle a request to delete a family's data

A parent can close their own account at the foot of the Children page. Use this when they ask you
by email instead, or when the account belongs to an admin.

1. Check the request comes from the email address the account signs in with. Reply to that
   address, not to a different one in the message.
2. See what would go:

   ```bash
   cd /srv/curriculum
   docker compose --env-file .deploy.env exec -u appuser app python -m auth delete-family <username>
   ```

   It prints the family id, how many children it has and every login in it, and changes nothing.
3. If that is the right family, erase it:

   ```bash
   docker compose --env-file .deploy.env exec -u appuser app python -m auth delete-family <username> --yes
   ```

4. Reply to the parent that it is done, and that the nightly backups holding the data are deleted
   as they expire (the number of days is `BACKUP_KEEP_DAYS` in `/srv/curriculum/backup.env`).

To remove one child only, the parent removes the child from Edit on the Children page.

What is removed and what is kept: [Deleting a child or a family](../reference/deleting-data.md).
