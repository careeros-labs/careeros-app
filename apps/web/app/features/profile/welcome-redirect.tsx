import { useListProfiles } from "@careeros/api-client";
import { useEffect } from "react";
import { useNavigate } from "react-router";

import { markOffered, wasOffered } from "../../lib/welcome-memory";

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
