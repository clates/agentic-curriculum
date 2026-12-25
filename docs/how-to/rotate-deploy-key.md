# Rotate the CI deployment key

1. Pause application releases and keep an independent operator session open.
2. Generate a replacement key pair in your approved key store. Transfer only its public key
   to the server. Add one line to the deploy user's `authorized_keys`, substituting the
   complete replacement public key after the restrictions.

   ```text
   command="/usr/local/sbin/curriculum-deploy.sh",restrict ssh-ed25519 PUBLIC_KEY ci-deploy
   ```

3. Replace the GitHub Actions secret `DEPLOY_SSH_KEY` with the matching private key.
   Keep the verified server host key in `DEPLOY_KNOWN_HOSTS` unchanged.
4. Remove the old public key line on the server. Confirm the new key appears only once
   with the forced command and restrictions.
5. After approval, resume releases and verify a fresh main deployment using the replacement key.
   Retire the previous private key in the key store.
