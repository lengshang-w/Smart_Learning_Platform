// C: Video intake, questions and published resources in the teacher workspace.
export const resourceViews = {
  '/teacher/video-intake': () => import('./views/VideoIntakeView.vue'),
  '/teacher/document-intake': () => import('./views/DocumentIntakeView.vue'),
  '/teacher/questions': () => import('./views/QuestionCreateView.vue'),
  '/teacher/resources': () => import('./views/FormalResourcesView.vue'),
}
