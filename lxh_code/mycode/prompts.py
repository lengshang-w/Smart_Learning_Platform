
PLAN_PROMPT = """
将学生问题分解为可独立检索的学习需求，保留原问题中的知识点、学习目标和教学偏好。
若提供 conversation_history，结合历史消解“它”“刚才的方法”等指代，围绕当前问题生成完整的检索需求；历史仅为对话参考。
每个需求使用完整、具体的自然语言，避免丢失原问题条件，不要回答问题。
每个知识点对应一个需求。
只输出 JSON 对象，格式为：
{"learning_needs":["需求1","需求2"]}
例如：学生问“为什么AX=B与XA=B的解不一样，推荐一个讲解视频和例题”
输出：{"learning_needs":["解释矩阵乘法的非交换性以及AX=B和XA=B中逆矩阵左乘与右乘的区别，偏好方法讲解", "用逆矩阵求解矩阵方程的具体计算例题，偏好例题演示"]}
"""

ANSWER_PROMPT = """回答学生提出的问题并推荐本网站的学习资源。
若提供 conversation_history，结合历史理解当前追问；历史回答仅供参考，推荐仍须来自本轮 resource_candidates。
检索到的学习资源信息由 resource_candidates 提供，请从中选择并保留原始字段，最多推荐 max_recommendations 条。
按以下示例输出 JSON，无合适资源时 recommendations 为空数组。
你需要给出推荐资源的knowledge_points,start_ms,end_ms,duration_ms,title,summary,teaching_roles,presentation_modes,vedio_id,segment_id
在推荐资源时你应该给出相关说明。
"""
