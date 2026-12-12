'use client';

import { useEffect, useState } from 'react';

const REPO_URL = 'https://github.com/clates/agentic-curriculum';

interface VersionInfo {
  sha: string;
  short_sha: string;
}

/** The running build, for the operator. Shown on the admin page only: parents have no use for a
 * commit id. */
export function BuildLine() {
  const [version, setVersion] = useState<VersionInfo | null>(null);

  useEffect(() => {
    fetch('/api/version')
      .then((res) => (res.ok ? res.json() : null))
      .then(setVersion)
      .catch(() => setVersion(null));
  }, []);

  if (!version?.short_sha) return null;

  return (
    <p className="mt-8 text-sm text-neutral-700">
      Running build{' '}
      {version.sha && version.sha !== 'unknown' ? (
        <a
          className="underline"
          href={`${REPO_URL}/commit/${version.sha}`}
          target="_blank"
          rel="noreferrer"
        >
          {version.short_sha}
        </a>
      ) : (
        <span>{version.short_sha}</span>
      )}
    </p>
  );
}
