"""A consumes the whole-video IDs from C's signed-off publication, never B mappings."""
from .uploads import UploadError


def formal_points(payload):
    if 'video_knowledge_point_ids' not in payload or payload.get('knowledge_point_source') == 'test_fixture':
        return []  # Legacy publications and fixture pools are not canonical knowledge evidence.
    ids, names = payload['video_knowledge_point_ids'], payload.get('video_knowledge_points')
    if (not isinstance(ids,list) or not isinstance(names,list) or len(ids)!=len(names) or len(ids)>3
            or any(not isinstance(x,str) or not x.strip() for x in ids+names)
            or len(set(ids))!=len(ids) or len(set(names))!=len(names)):
        raise UploadError('INVALID_FORMAL_POINTS','正式知识点 ID 与名称不一致，不能创建学习依据',503)
    return [{'id':identifier,'name':name} for identifier,name in zip(ids,names)]
