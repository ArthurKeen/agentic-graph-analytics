/** What each control and term means, shown in a bubble on hover or focus.
 *
 * One file, so the wording stays consistent and one test can say that every
 * action, status and step has a hint. A hint says what happens next or what a
 * term means. It never repeats the label. */

/** Keyed by menu item id. The same action reads the same on every surface. */
export const ACTION_HINTS: Record<string, string> = {
  // Ways to analyze
  "autonomous-analysis": "Reads the graph's schema, picks the analyses itself and writes a report. Nothing to fill in.",
  "quick-analysis": "Type one question and get a report that answers it.",
  "guided-analysis": "Answer a short interview about your goals. The answers become requirements you approve before anything runs.",
  "detailed-analysis": "Create a run from your approved requirements, look it over, then start it.",
  // Workspace
  "create-workspace": "Start a separate space with its own databases, runs and reports.",
  "create-connection-profile": "Save how to reach an ArangoDB database.",
  "create-workflow-run": "Create a run without starting it, and choose how its steps work.",
  "upload-document": "Add a requirements document. Analyses can be planned from it.",
  "import-workspace": "Load a workspace from an exported file.",
  "edit-workspace": "Change the name, project, description and tags.",
  "export-workspace": "Download this workspace's records as one file. Passwords are not included.",
  "archive-workspace": "Hide this workspace. Its records are kept.",
  // Runs
  "view-pipeline": "Show what the run found and each step it took.",
  "start-run": "Start the run now. You can leave the page while it works.",
  "retry-run": "Start this run again from the first step.",
  "resume-run": "Continue from the paused step.",
  "delete-run": "Permanently remove this run with its reports and analyses.",
  "view-step-details": "Show the step's timing, output and errors.",
  "view-run-results": "Show what the run produced.",
  // Reports
  "view-report": "Open the report.",
  "publish-report": "Save a final copy that cannot change. Its run can then no longer be deleted.",
  // Setup
  "discover-graph": "Read the database's graphs and collections, so that one can be analyzed.",
  "verify-connection": "Check that the database can be reached with these credentials.",
  "delete-connection-profile": "Remove the saved connection. The database is not touched.",
  "delete-graph-profile": "Remove the saved description of this graph. The graph is not touched.",
  "start-requirements-copilot": "Answer a short interview about your goals. It drafts requirements for you to approve.",
  "reopen-requirements-copilot": "Revise the approved requirements. The current version is kept.",
  // General
  "open-in-canvas": "Open this item.",
  "view-info": "Show its type, description and ID.",
  "copy-id": "Copy the ID, for the API or a support request.",
  "copy-run-id": "Copy the run's ID, for the API or a support request.",
  "copy-report-id": "Copy the report's ID, for the API or a support request.",
  "copy-error": "Copy the full error text.",
  "go-home": "Ask a question, see what is running and read the latest findings.",
  "show-help": "Explain how the workspace fits together."
};

export const STATUS_HINTS: Record<string, string> = {
  queued: "Created but not started.",
  pending: "Waits for the steps before it.",
  running: "Working now. It keeps going if you leave the page.",
  cancelling: "Stops when the current step ends.",
  paused: "Waiting to be resumed.",
  completed: "Finished. Single analyses inside it can still have failed.",
  succeeded: "Finished without errors.",
  failed: "Stopped by an error. Open it to see the cause.",
  cancelled: "Stopped by a person.",
  interrupted: "The service restarted while it was running. Run it again.",
  skipped: "Not needed for this run.",
  ready: "Finished and ready to read.",
  draft: "Can still change. Publish it to make it final.",
  published: "Final. This version cannot be changed."
};

/** Keyed by the step ids the supervisor uses. */
export const STEP_HINTS: Record<string, string> = {
  schema_analysis: "Reads the graph's collections and works out what they represent.",
  requirements_extraction: "Turns your question or documents into goals to analyze for.",
  use_case_generation: "Chooses which questions to ask of the graph.",
  template_generation: "Sets the algorithm, the collections and the engine for each question.",
  execution: "Runs the algorithms on the graph analytics engine.",
  reporting: "Turns the results into findings, charts and a report.",
  catalog_persistence: "Saves the results, so that they can be compared later."
};

export const ALGORITHM_HINTS: Record<string, string> = {
  pagerank: "Ranks items by how many important items link to them.",
  wcc: "Finds groups of items with any path between them.",
  scc: "Finds groups in which every item can reach every other, following link direction.",
  label_propagation: "Finds communities: items linked more to each other than to the rest.",
  betweenness: "Finds bridges: items that lie on many shortest paths between others.",
  betweenness_centrality: "Finds bridges: items that lie on many shortest paths between others."
};

export const TERM_HINTS = {
  activeGraph: "New analyses run on this graph. Changing it does not affect finished runs.",
  confidence: "How sure the AI that wrote the finding is of it. Check important findings against the data.",
  runDuration: "From the start of the first step to the end of the last.",
  results: "Rows the algorithm wrote to its result collection.",
  algorithm: "The graph algorithm used. Hover a name to see what it finds.",
  analysisTime: "Time on the engine, without starting it or loading the graph.",
  parallelSteps: "These steps do not wait for each other.",
  runsGroup: "Each analysis you started, newest first.",
  reportsGroup: "What finished runs wrote. Open one to read it, export it or publish it.",
  analyzingGroup: "The graph new analyses run on.",
  inputsGroup: "Requirements and documents that analyses are planned from.",
  setupGroup: "Databases, other graphs, saved analyses and data retention.",
  "analysis-catalog": "Every analysis ever run here, to search and compare.",
  "use-cases": "Reusable questions and the settings that answer them.",
  retention: "How long results are kept before they are deleted.",
  addMenu: "Add a workspace, connection, run or document.",
  workspaceMenu: "Edit, export or archive this workspace.",
  newAnalysis: "Four ways to start, from fully automatic to fully specified.",
  home: "Ask a question, see what is running and read the latest findings.",
  connectDatabase: "The first step. Analyses need a database to read from.",
  moreActions: "All actions for this item, including delete.",
  help: "What the parts of this workspace are for.",
  graphChoice: "The graph to analyze.",
  workflowMode: "Several at once finishes sooner. One at a time is easier on a small engine.",
  cancelRun: "Stops the run when its current step ends. Finished steps are kept."
} as const;

export function algorithmHint(algorithm: string): string | undefined {
  return ALGORITHM_HINTS[algorithm.toLowerCase()];
}
