# Verify the visitor address used for login

1. From an approved test client with a known public address, use a synthetic account in
   staging. Record the expected source address for the client’s network.
2. Have the proxy operator confirm that the HTTPS proxy overwrites `X-Forwarded-For` with
   the client address and sets `X-Forwarded-Proto` to the original scheme.
3. Use the synthetic account for one unsuccessful staging sign-in. Compare the
   address recorded in the test account's `login_attempt` key with the expected address.
   Keep the address out of public reports.
4. If the recorded address is a Docker gateway or an intermediate proxy, pause rollout.
   Correct address forwarding and repeat the check for each enabled IP family. Remove
   the synthetic test record using the [account management guide](manage-accounts.md).

[Why the login needs the visitor address](../explanation/login-and-https.md#why-the-proxy-has-to-write-the-visitors-address).
