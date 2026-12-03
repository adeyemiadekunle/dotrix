// The API behind the store. Signed in, /w/{slug} of one of your workspaces loads it from the API
// into the same shapes the screens read (src/data/types.ts), so screens don't change; the demo
// workspace (/w/dotrix, seeded) stays in this browser.
export { isDemo, isLive, live, onLoaded, reloadAgents } from "./live/core";
export { clearLive, homeSlug, loadWorkspace, signOutLive, startDestination } from "./live/workspace";
export {
  attachmentRemoved,
  commentDeleted,
  commentEdited,
  commentPosted,
  commentReacted,
  filesAttached,
  issueFileAttached,
  liveCommentById,
  liveCommentsOf,
  prefetchIssue,
  taskCreated,
  taskMoved,
  taskPatched,
  taskRanked,
  taskStarred,
  tasksDeleted,
} from "./live/tasks";
export { notifsRead, projectChanged, projectCreated, projectDeleted, projectStarred, roleChanged } from "./live/projects";
export {
  automationAdded,
  automationRemoved,
  automationToggled,
  documentUploaded,
  fileDeleted,
  fileDuplicated,
  fileRenamed,
  knowledgeSaved,
} from "./live/knowledge";
export { codingRunDecided, codingSessionDecided, runChangesDecided } from "./live/coding";
