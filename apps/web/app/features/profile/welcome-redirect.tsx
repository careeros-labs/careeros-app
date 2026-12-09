import { useListProfiles } from "@careeros/api-client";
import { useEffect } from "react";
import { useNavigate } from "react-router";

// Per device is enough: it only decides whether to offer the welcome steps again.
const OFFERED = "careeros.welcome-offered";

function wasOffered(): boolean {
  try {
    return localStorage.getItem(OFFERED) === "1";
  } catch {
    return true;
  }
}

function markOffered() {
  try {
    localStorage.setItem(OFFERED, "1");
  } catch {
    // Storage blocked (private window): the user is simply not sent again this time.
  }
}

/** Sends a signed-in user who has no profile yet to /welcome, once. */
export function WelcomeRedirect() {
  const profiles = useListProfiles();
  const navigate = useNavigate();
  const shouldGo = profiles.data?.length === 0 && !wasOffered();
  useEffect(() => {
    if (!shouldGo) return;
    markOffered();
    void navigate("/welcome");
  }, [shouldGo, navigate]);
  return null;
}
