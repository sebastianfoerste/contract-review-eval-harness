"use client";

import { useEffect, useState } from "react";

type Me = { signedIn: false } | { signedIn: true; name: string; simulated: boolean; kind: string };

export function ViewerBanner() {
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/me", { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          setMe({ signedIn: false });
          return;
        }
        setMe((await response.json()) as Me);
      })
      .catch(() => {
        if (!controller.signal.aborted) setMe({ signedIn: false });
      });
    return () => controller.abort();
  }, []);

  let text = "Checking the session…";
  if (me && !me.signedIn) {
    text = "You are not signed in. A score is shown on this page and is not saved. Sign in with Grok Bot to keep runs and compare them.";
  } else if (me?.signedIn && me.simulated) {
    const name = me.name || "This viewer";
    text = `${name} is a simulated preview viewer on the dev server, not a signed-in account. Scores are still saved locally so the history can be tried.`;
  } else if (me?.signedIn) {
    text = me.name
      ? `Signed in as ${me.name}. Scoring runs are saved to your history.`
      : "Signed in. Scoring runs are saved to your history.";
  }

  return <p className="banner" role="status">{text}</p>;
}
