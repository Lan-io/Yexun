import { durationParts } from "../lib/units";
import { Roll } from "./Roll";

/** Renders a duration in seconds using the exact same rules as `durationText`. */
export function Duration({ seconds, roll = false, quick = false }: { seconds: number; roll?: boolean; quick?: boolean }) {
  const parts = durationParts(seconds);
  return (
    <>
      {parts.map((part, i) => (
        <span key={part.unit}>
          {i === 0 && roll ? (
            <Roll value={part.value} quick={quick} />
          ) : part.pad ? (
            String(part.value).padStart(2, "0")
          ) : (
            part.value
          )}
          <small>{part.unit}</small>
        </span>
      ))}
    </>
  );
}
