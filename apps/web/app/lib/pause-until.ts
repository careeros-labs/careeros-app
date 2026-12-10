/**
 * The "until" day for a 7-day Autopilot pause, as a local YYYY-MM-DD. The API counts the until day
 * itself, so today + 6 is 7 days in all. The top-bar pill and the Autopilot page both use this.
 */
export function pauseUntilForSevenDays(): string {
  const day = new Date();
  day.setDate(day.getDate() + 6);
  return day.toLocaleDateString("en-CA");
}
