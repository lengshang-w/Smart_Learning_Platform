"""Read-only playback of formally published resources for A."""
from .uploads import UploadError


class PlaybackService:
    def __init__(self, database, publication, store):
        self.db, self.publication, self.store = database, publication, store

    def get(self, *, video_id=None, segment_id=None):
        if (video_id is None) == (segment_id is None):
            raise UploadError('INVALID_RESOURCE_ID', '请指定一个视频 ID 或片段 ID')
        with self.db.connection() as connection:
            query = '''SELECT r.result_id,v.video_id,v.oss_bucket,v.oss_object_key
                FROM video_understandings r JOIN videos v USING(video_id) WHERE r.review_status='published' '''
            rows = connection.execute(query + ('AND v.video_id=?' if video_id is not None else 'ORDER BY r.result_id'),
                                      (video_id,) if video_id is not None else ()).fetchall()
        segment = None
        for row in rows:
            payload = self.publication.read_published(row['result_id'])
            if segment_id is not None:
                segment = next((item for item in payload['segments'] if item['segment_id'] == segment_id), None)
                if segment is None:
                    continue
            break
        else:
            raise UploadError('RESOURCE_NOT_FOUND', '正式视频或片段不存在，或尚未发布', 404)
        try:
            signed = self.store.sign(row['oss_bucket'], row['oss_object_key'])
        except Exception:
            raise UploadError('URL_UNAVAILABLE', '暂时无法获取播放地址，请稍后重试', 503)
        start = segment['start_ms'] if segment else 0
        end = segment['end_ms'] if segment else payload['duration_ms']
        result = {'ok': True, 'videoId': row['video_id'], 'segmentId': segment_id,
                  'videoTitle': payload['video_title'], 'title': segment['title'] if segment else payload['video_title'],
                  'startMs': start, 'endMs': end, 'durationMs': end - start,
                  'videoDurationMs': payload['duration_ms'], 'reviewStatus': 'published', **signed}
        if segment:
            result.update(summary=segment['summary'], knowledgePoints=segment['knowledge_points'],
                          teachingRoles=segment['teaching_roles'], presentationModes=segment['presentation_modes'])
        result['segments'] = [
            {'segmentId': item['segment_id'], 'videoId': row['video_id'],
             'title': item['title'], 'startMs': item['start_ms'], 'endMs': item['end_ms'],
             'durationMs': item['duration_ms'], 'summary': item['summary'],
             'knowledgePoints': item['knowledge_points'], 'teachingRoles': item['teaching_roles'],
             'presentationModes': item['presentation_modes']}
            for item in sorted(payload['segments'], key=lambda item: item['start_ms'])
        ]
        return result
