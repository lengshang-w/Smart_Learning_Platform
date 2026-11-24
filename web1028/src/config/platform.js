// A/B/C/D are delivery owners, not authentication roles.
export const roles = [
  { id: 'student', label: '学生端', short: '学', home: '/student/home', tagline: '让每一步学习，都有方向。', description: '从课程出发，连接学习资源、个性化路径与学习反馈。', sections: ['我的学习', '学习支持', '后续扩展'] },
  { id: 'teacher', label: '教师端', short: '教', home: '/teacher/home', tagline: '连接教学内容与学习反馈。', description: '组织课程、准备资源，在同一个工作区查看教学进展。', sections: ['教学工作', '资源制作'] },
  { id: 'admin', label: '管理员端', short: '管', home: '/admin/home', tagline: '在一个工作区，管理平台。', description: '预留平台管理与知识库维护入口，具体权限和功能待确认。', sections: ['平台管理', '知识服务'] },
]
const page = (role, slug, title, icon, group, owner, description, areas, extra = {}) => ({ role, path: `/${role}/${slug}`, title, icon, group, owner, description, areas, ...extra })
export const pages = [
  page('student', 'home', '今日学习', 'home', '我的学习', 'A', '学习安排、最近进度与常用入口。', ['今日安排', '继续学习', '学习概览'], { home: true }),
  page('student', 'course-content', '课程内容', 'book', '我的学习', 'A', '按照课程—章—小节目录进入视频学习；小节测验本周暂缓。', ['课程目录', '学习内容', '笔记与学习支持'], { tabs: ['视频学习', '小节测验', '学习笔记'], deferredTabs: ['小节测验'], layout: 'split', action: '进入学习', related: '/student/player' }),
  page('student', 'learning', '个性化路径', 'path', '我的学习', 'A', '按课程顺序查看学习节点与下一步安排。', ['课程学习路径', '节点详情与学习依据'], { action: '重新规划' }),
  page('student', 'resources', '资源中心', 'library', '我的学习', 'A', '查找已发布的学习资源，并进入对应片段。', ['资源筛选', '学习资源列表', '资源详情'], { tabs: ['全部资源', '推荐资源'], related: '/student/player' }),
  page('student', 'student-twin', '学生画像', 'chart', '我的学习', 'A', '查看学习表现、变化趋势与对应的学习证据。', ['能力概览与数值表', '学习趋势', '证据与解释'], { tabs: ['画像概览', '学习证据'] }),
  page('student', 'player', '片段播放', 'play', '我的学习', 'A', '从课程、资源推荐或智能助手引用进入视频片段。', ['视频播放区域', '片段信息与时间定位'], { contextual: true, layout: 'player' }),
  page('student', 'assistant', '智能助手', 'spark', '学习支持', 'D', '围绕学习问题，连接专业知识与相关学习资源。', ['对话记录', '问题与回答', '知识引用与资源推荐'], { layout: 'split', action: '发送问题' }),
  page('student', 'assignments', '作业', 'edit', '后续扩展', 'A', '作业本阶段暂缓；小节测验入口保留，本周暂缓实现。', [], { deferred: true }),
  page('student', 'interaction', '班级互动', 'users', '后续扩展', 'A', '本阶段只保留入口，后续确认互动功能。', [], { deferred: true }),
  page('student', 'profile', '个人中心', 'user', '后续扩展', 'A', '统一登录已提供，个人资料与账号维护后续接入。', [], { deferred: true }),
  page('teacher', 'home', '教学工作台', 'home', '教学工作', 'B', '课程组织、教学查看与资源制作的统一入口。', ['课程内容动态', '最近学习结果', '教学概览'], { home: true }),
  page('teacher', 'courses', '课程组织', 'book', '教学工作', 'B', '查看完整课程树，选择章、小节后绑定正式视频并发布；班级与学生在本页维护。', ['完整课程树（课程—章—小节）', '所选小节资源绑定与选择弹窗', '发布配置'], { tabs: ['课程资源绑定', '班级与学生', '知识点与必学项'], tabAreas: { '班级与学生': ['班级维护', '班级学生名单', '课程学生名单'], '知识点与必学项': ['课程知识点', '必学项配置'] }, layout: 'split', action: '发布课程内容' }),
  page('teacher', 'sections/:sectionId/quiz', '查看测验', 'list', '教学工作', 'B', '查看小节测验，从同类别题库选题并设置分值。', [], { contextual: true }),
  page('teacher', 'results', '教学查看', 'list', '教学工作', 'B', '从学生列表进入学生画像，查看画像中的学习证据；测验结果本周暂缓。', ['课程与班级筛选', '学生列表与查看画像入口', '学习记录摘要'], { tabs: ['学生学情', '测验结果'], deferredTabs: ['测验结果'], portraitEntry: true }),
  page('teacher', 'students/:studentId/portrait', '学生画像详情', 'chart', '教学工作', 'B', '教师侧查看目标学生画像及证据，复用 A 的展示组件；数据范围权限校验本周暂缓。', ['能力概览与数值表', '学习趋势', '证据与解释'], { contextual: true, studentPortrait: true, tabs: ['画像概览', '学习证据'], returnTo: '/teacher/results', returnLabel: '返回学生列表' }),
  page('teacher', 'portraits', '课程画像', 'chart', '教学工作', 'B', '聚合课程学习情况；原指标保留，缺少测验等输入时显示缺失状态。班级画像本阶段暂缓。', ['学习参与率', '课程学习进度', '测验表现（本周缺少测验数据时不可计算）'], { tabs: ['课程画像'] }),
  page('teacher', 'course-categories', '课程类别', 'book', '资源制作', 'B', '创建课程类别，查看和维护类别知识点集。', ['课程类别', '知识点集']),
  page('teacher', 'video-intake', '视频理解', 'video', '资源制作', 'C', '上传视频、查看分析任务，在草稿审核中播放原视频并核对片段起止时间和标注。', ['视频上传与费用估算', '后台分析任务', '播放器、片段信息与审核确认'], { tabs: ['视频上传', '分析任务', '草稿审核'], action: '上传视频' }),
  page('teacher', 'document-intake', '上传文档', 'book', '资源制作', 'C', '选择课程类别，上传 PDF 并保存到资源库。', ['文档上传', '已保存文档', '知识库更新']),
  page('teacher', 'questions', '新建题目', 'edit', '资源制作', 'C', '选择类别，录入并确认单选或多选题。', ['类别与知识点', '题目编辑', '预览确认']),
  page('teacher', 'resources', '正式资源库', 'library', '资源制作', 'C', '按课程类别浏览正式视频、片段、文档和题目。', ['课程类别', '正式视频与片段', '正式文档', '正式题目'], { tabs: ['视频与片段', '文档', '题目'] }),
  page('admin', 'home', '平台概览', 'home', '平台管理', 'B', '平台概览位置已预留，指标与权限范围待确认。', ['平台概览', '运行信息', '管理入口'], { home: true, proposed: true }),
  page('admin', 'accounts', '账号与角色', 'users', '平台管理', 'B', '预留统一账号和角色管理位置。', ['账号列表', '角色与访问范围'], { proposed: true }),
  page('admin', 'tasks', '任务与调用记录', 'list', '平台管理', 'B/C', '预留授权范围内的处理任务与调用记录查看位置。', ['后台任务', '调用记录与失败原因'], { tabs: ['处理任务', '调用记录'], proposed: true }),
  page('admin', 'knowledge', '知识库管理', 'library', '知识服务', 'D', '预留知识资料、知识构建和资源索引的维护位置。', ['资料与构建任务', '知识内容预览', '索引状态'], { tabs: ['专业知识库', '资源索引库', '检索日志'], proposed: true }),
]
export const findPage = path => pages.find(item => item.path === path)
export const rolePages = role => pages.filter(item => item.role === role && !item.contextual)
export const homeLinks = {
  student: ['/student/course-content', '/student/learning', '/student/resources', '/student/student-twin'],
  teacher: ['/teacher/courses', '/teacher/results', '/teacher/portraits', '/teacher/video-intake'],
  admin: ['/admin/accounts', '/admin/tasks', '/admin/knowledge'],
}
