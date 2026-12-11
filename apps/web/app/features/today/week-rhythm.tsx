import { useGetWeeksRhythm } from "@careeros/api-client";
import { Link } from "react-router";

/** "Weekly review: 3 of 4 weeks reviewed". No streak and no alarm; nothing before the first review. */
export function WeekRhythm() {
  const rhythm = useGetWeeksRhythm();
  if (!rhythm.data || rhythm.data.counted === 0) return null;
  return (
    <p className="text-small text-muted">
      <Link to="/autopilot" className="underline">
        Weekly review
      </Link>
      : {rhythm.data.text}
    </p>
  );
}
