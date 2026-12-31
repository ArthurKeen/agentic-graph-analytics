import type { ContextMenuItem } from "./types";

export interface AnalysisModeHandlers {
  onAutonomous: () => void;
  onQuick: () => void;
  onGuided: () => void;
  onDetailed: () => void;
  isStartingAutonomous?: boolean;
}

/** The ways to analyze, least effort first. The rail's menu and the start page
 * both list these. */
export function buildAnalysisModes({
  onAutonomous,
  onQuick,
  onGuided,
  onDetailed,
  isStartingAutonomous = false
}: AnalysisModeHandlers): ContextMenuItem[] {
  return [
    {
      id: "autonomous-analysis",
      label: "Autonomous",
      description: "Picks the analyses from the schema",
      disabled: isStartingAutonomous,
      onSelect: onAutonomous
    },
    {
      id: "quick-analysis",
      label: "Quick",
      description: "One question, one report",
      onSelect: onQuick
    },
    {
      id: "guided-analysis",
      label: "Guided",
      description: "Answer a few questions first",
      onSelect: onGuided
    },
    {
      id: "detailed-analysis",
      label: "Detailed",
      description: "From approved requirements",
      onSelect: onDetailed
    }
  ];
}
