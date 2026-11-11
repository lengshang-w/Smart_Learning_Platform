-- Move the existing linear algebra vocabulary to the same category ID used by C.
CREATE TABLE course_categories (
    category_id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL UNIQUE CHECK(length(trim(name)) > 0),
    knowledge_set_name TEXT NOT NULL CHECK(length(trim(knowledge_set_name)) > 0),
    owner_teacher_id TEXT REFERENCES users(user_id),
    knowledge_revision INTEGER NOT NULL DEFAULT 0 CHECK(knowledge_revision >= 0),
    created_at TEXT NOT NULL
) STRICT;

INSERT INTO course_categories (category_id, name, knowledge_set_name, owner_teacher_id, created_at)
VALUES ('linear-algebra-test', '线性代数类', '线性代数类知识点集',
        (SELECT user_id FROM users WHERE username='teacher' AND role='teacher' AND status='active'),
        strftime('%Y-%m-%dT%H:%M:%fZ', 'now'));

ALTER TABLE courses ADD COLUMN category_id TEXT REFERENCES course_categories(category_id);
UPDATE courses SET category_id='linear-algebra-test'
WHERE course_id=COALESCE(
    (SELECT course_id FROM courses WHERE course_id='e62a9fe6-37e8-4e5f-9794-71fed3e61df6'),
    (SELECT min(course_id) FROM courses WHERE name='线性代数与空间解析几何' HAVING count(*)=1)
);

ALTER TABLE knowledge_points RENAME TO legacy_knowledge_points;
ALTER TABLE video_points RENAME TO legacy_video_points;

CREATE TABLE knowledge_points (
    point_id TEXT PRIMARY KEY NOT NULL,
    category_id TEXT REFERENCES course_categories(category_id),
    course_id TEXT REFERENCES courses(course_id),
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    sort_order INTEGER NOT NULL CHECK(sort_order >= 1),
    created_by TEXT REFERENCES users(user_id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((category_id IS NULL) != (course_id IS NULL)),
    UNIQUE(category_id, name),
    UNIQUE(category_id, sort_order),
    UNIQUE(course_id, name),
    UNIQUE(course_id, sort_order)
) STRICT;

-- Unlinked courses retain their existing private points during B's transition.
INSERT INTO knowledge_points (point_id,category_id,course_id,name,sort_order,created_at,updated_at)
SELECT p.point_id,c.category_id,CASE WHEN c.category_id IS NULL THEN p.course_id END,
       p.name,p.sort_order,p.created_at,p.updated_at
FROM legacy_knowledge_points p JOIN courses c USING(course_id);

-- Fresh environments use the same original IDs and order. A populated
-- legacy vocabulary takes precedence, including any confirmed additions.
WITH seed(point_id,name,sort_order,created_at,updated_at) AS (VALUES
    ('5db09ce4-28c4-408f-b6e0-74ea8c7af5c3', '矩阵的概念与分类', 1, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('0be30226-96d4-4f75-bc00-fb03b108e272', '矩阵的加法与数乘', 2, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('8740755b-568c-4960-af7c-53f7d7d76fdb', '矩阵乘法及其运算规律', 3, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('5a0aab33-a28e-442a-aef3-c08aba2f8495', '矩阵的转置及其性质', 4, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('95e275b4-befd-4203-8a5c-6145ee734797', '线性方程组的矩阵表示', 5, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('23ba3875-0c96-439a-9645-123bf9d86e59', '高斯消元法', 6, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('91e98d16-c79a-4dee-9ae0-05d1eb95cb79', '矩阵的初等行变换与初等列变换', 7, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('a73ad986-aa3e-4209-a3b6-47b39f08207c', '阶梯形矩阵与行最简形矩阵', 8, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('b6afa7e5-0f71-49ea-adc9-cd0bb6b9610b', '矩阵等价', 9, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('84332403-858c-4742-b818-589f310fe59a', '初等矩阵及其作用', 10, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('ad7cce35-1bf9-4314-b663-65fa42dd04bc', '逆矩阵的定义与性质', 11, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('2dfd8143-d95e-4990-9576-040062bb4266', '矩阵可逆性的判定', 12, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('2bd3b0d6-b045-492f-b199-716cc56c6928', '初等行变换求逆矩阵', 13, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('eb763cbf-e7d1-4eef-b2cd-0394a641cbb6', '矩阵方程的求解', 14, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('7b0f561e-8cc4-4c73-bf19-df3ac779227d', '分块矩阵及其运算', 15, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4175e154-fd8f-481b-828a-2984be802464', 'n阶行列式的定义', 16, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('29f32142-4a7f-41e0-b683-c71e2e58482d', '排列与逆序数', 17, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('3c6c4f34-ee03-47e7-a1f1-a56596e78b03', '行列式的基本性质', 18, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('41c8b8ac-792c-474d-a796-357d07ab152c', '余子式与代数余子式', 19, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('e1f572bf-e055-47cd-a7e1-704603119eb2', '行列式按行或列展开', 20, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('7cb0c6e0-f1ff-4f3f-91e3-1f7ee14148c6', '行列式的计算方法', 21, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('6d52385d-e563-4838-a586-8d8595aea52d', '矩阵乘积的行列式', 22, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('c7f5c79c-80ba-40b1-9643-eec94f166377', '伴随矩阵及其性质', 23, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('18353c49-5a52-42fa-9782-454f24c8e21f', '伴随矩阵法求逆矩阵', 24, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('721ceda5-31e5-40f2-8ba6-1d5ed9c8a96c', '拉普拉斯展开定理', 25, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('bfb69918-71a8-44e6-a7d1-62b24b8ef40b', '克拉默法则', 26, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('79d9c3e9-908f-4141-b833-6f4082edfd78', '矩阵秩的定义', 27, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('24c314ba-5f05-49f0-a3f8-79b48ba064d4', '初等变换求矩阵的秩', 28, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('27f25d74-bbe0-4f11-9d4e-67967096584a', '矩阵秩的基本性质', 29, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('90f8b20f-029a-4f5d-bc38-0efca42cc580', '满秩矩阵与可逆矩阵', 30, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('cd6a314d-ce8e-4412-a1b5-f311362e1e20', '空间直角坐标系', 31, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('09ab6534-1409-45e3-a3e2-501949821cfe', '空间向量及其坐标表示', 32, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('e14314d5-7c79-46e3-bb48-a8708d07e6cb', '空间向量的加法与数乘', 33, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4af8e7a6-a9b2-485a-9c43-7e7f2bebcbed', '向量的模与单位向量', 34, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('c74c2e0e-d4f0-4a75-8ce0-13f7559f8df7', '向量的内积', 35, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('6a13393b-6546-4ccb-a70e-7a9935c5997f', '向量的外积', 36, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('88ab73f4-3384-4c58-ac99-0fb9a4c74182', '向量的混合积', 37, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('ea4bc824-0b50-4cf8-a104-3c0269b51640', '向量平行、垂直与共面的判定', 38, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('ef178ac6-ffde-4577-b942-e377225625cf', '平面方程及其求法', 39, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('720753ce-0e8b-4526-9c2c-b41c9dba1220', '平面之间的位置关系', 40, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('50fa75a9-5939-4168-9072-85968eb737f3', '空间直线方程及其求法', 41, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('f981c667-a54c-4011-9fe1-33f922e8d4ce', '空间直线之间的位置关系', 42, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('adaadd04-5838-436d-8166-7910b1dc9669', '直线与平面的位置关系', 43, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('7aa66a4d-3768-42ca-8d27-d40903194025', 'n维向量与向量空间', 44, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('0634da80-b41d-403b-b041-ceb72991e0cc', '向量子空间', 45, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('b9ea5ba9-882d-4d6f-80d9-89869f51b26b', '向量的线性组合与线性表示', 46, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('8bc88227-f1a5-492a-aace-3672e7d456d3', '向量组的线性相关与线性无关', 47, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('93dc9e7b-fde2-4706-b9d6-1895eb464996', '向量组线性相关性的判定', 48, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('5bed20ae-bcde-4486-b209-70e6f0b01aa0', '向量组的极大线性无关组', 49, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('1a658213-ef3e-4bec-9518-45b98d68c609', '向量组的秩', 50, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('1c68dad5-1de9-4374-9e41-fc01fcdc77c5', '向量组的秩与矩阵秩的关系', 51, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('90ba6f94-3b69-40a0-9d10-69d18d592a9f', '向量空间的基与维数', 52, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('12504f56-b6a8-4ce5-950f-275128619823', '向量在基下的坐标', 53, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('c1b20e54-e891-4deb-9b67-460d42c2eca1', '齐次线性方程组有非零解的条件', 54, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('9f1ed51f-6c74-4d52-b23b-13c56a8b0fb3', '齐次线性方程组的基础解系', 55, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('68ae44d1-3810-4740-b738-bf05dd906432', '齐次线性方程组的通解', 56, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('7c89cafe-e863-4886-9be8-4a545af444f6', '非齐次线性方程组有解的条件', 57, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('9d974f74-089e-4845-a3fd-d438f4e18d6c', '非齐次线性方程组解的结构与通解', 58, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('f6432869-fcdd-4548-8456-4cf195b64ccf', '特征值与特征向量的定义', 59, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('a45bd01e-983a-4a82-8c76-85de8b4b1ed4', '特征多项式与特征方程', 60, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('02dab886-4b5b-474c-b20f-c8e8f60c04d7', '特征值与特征向量的计算', 61, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('ab501595-2bee-474b-889b-c7965561c93e', '特征值与特征向量的性质', 62, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4024c90f-fcc9-4e76-a4bd-9c05231f73ac', '相似矩阵及其性质', 63, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('11faca6c-30ec-4c9d-8db8-b49f1c3aed83', '矩阵相似对角化的条件与方法', 64, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('488ab945-87d7-4319-925a-158ef15bad72', 'n维向量的内积与正交性', 65, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('a6876acb-69b2-4ddb-a25a-9c3d51443510', '施密特正交化', 66, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('8d44a4f5-dab9-4794-a2b6-2747e2388053', '标准正交向量组', 67, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('2fbcbcc5-2b57-4172-9cb9-05f7dfdcace0', '正交矩阵及其性质', 68, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4dbaa5f6-d547-4871-a9cb-61bf49a7c43d', '矩阵的QR分解', 69, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('2243322f-c659-4e90-b70b-b80ab620c8d5', '实对称矩阵的特征性质', 70, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('718f1ccf-889d-4433-a13b-25b030075575', '实对称矩阵的正交对角化', 71, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('b82043cd-044c-4edd-853f-20a14901ff8c', '二次型及其矩阵表示', 72, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('0ecc6fbb-d7cf-49aa-b1e3-a7ce4dce6591', '矩阵合同与二次型变换', 73, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('1b6cb5f1-7026-4c15-ba7f-b856e6171690', '二次型的标准形', 74, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('2868b6b8-76be-4de5-b52b-7d1ace0c4ab6', '配方法化二次型为标准形', 75, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('7ccaa5a1-adf2-4fed-8dfd-fddf626a4707', '正交变换化二次型为标准形', 76, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('0d783f2f-ab85-4455-9fd9-6ae2eeaeeb9d', '正定二次型与正定矩阵', 77, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('098e1adc-c2b6-4d92-87ab-bec73291c8c7', '正定性的判定', 78, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4a52292b-7d8c-46c0-9c59-490b45c47bf2', '空间曲面方程', 79, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('3e6b5339-2720-42fd-b9b4-59d9b0985405', '空间曲线方程', 80, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('1c33fb64-7de0-47c1-bf8d-5620fb94ada4', '椭球面的标准方程与几何性质', 81, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('f9f0fdf9-e7a8-43e0-8101-f2ce59bc6c15', '抛物面的标准方程与几何性质', 82, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('4e7c87fb-7bea-41fc-9848-ac091ad84356', '双曲面的标准方程与几何性质', 83, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('84504b4c-64d3-459b-8527-4b0ddf51abb5', '线性空间的定义与性质', 84, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('d1c772f5-d5f9-4415-b6c4-a802acb1474b', '线性子空间的判定', 85, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('037ce2e6-c909-4dcd-a714-4e4cdd945ae9', '抽象线性空间的基与维数', 86, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('d76087a8-d387-4e41-9294-110de3a94a0e', '基变换与坐标变换', 87, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('66bd244a-457b-4975-8d7f-b8898b0bce72', '欧氏空间与内积', 88, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('0843ec11-e312-46ee-9a73-26926ee91b10', '欧氏空间的标准正交基', 89, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('551cbc6a-7c38-4948-bb43-12b3eddbb444', '线性变换的定义与性质', 90, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('f4d24266-f6ce-4685-a2e9-50450a83e23c', '线性变换的运算', 91, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z'),
    ('586a71cc-8547-4118-bde5-eb8e5310e50d', '线性变换的矩阵表示', 92, '2026-11-02T13:56:33.579Z', '2026-11-02T13:56:33.579Z')
)
INSERT INTO knowledge_points (point_id,category_id,name,sort_order,created_at,updated_at)
SELECT point_id,'linear-algebra-test',name,sort_order,created_at,updated_at FROM seed
WHERE NOT EXISTS (SELECT 1 FROM knowledge_points WHERE category_id='linear-algebra-test');

UPDATE course_categories SET knowledge_revision=max(1,COALESCE(
    (SELECT knowledge_revision FROM courses WHERE category_id='linear-algebra-test'),0
)) WHERE category_id='linear-algebra-test';

CREATE TABLE video_points (
    video_id TEXT NOT NULL REFERENCES videos(video_id),
    point_id TEXT NOT NULL REFERENCES knowledge_points(point_id),
    PRIMARY KEY(video_id, point_id)
) STRICT;
INSERT INTO video_points SELECT video_id,point_id FROM legacy_video_points;
DROP TABLE legacy_video_points;
DROP TABLE legacy_knowledge_points;
CREATE INDEX idx_video_points_video ON video_points(video_id);

CREATE TRIGGER category_point_immutable BEFORE UPDATE ON knowledge_points
WHEN OLD.category_id IS NOT NULL OR NEW.category_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Category knowledge points are append-only');
END;
CREATE TRIGGER category_point_no_delete BEFORE DELETE ON knowledge_points
WHEN OLD.category_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Category knowledge points are append-only');
END;
CREATE TRIGGER category_point_revision AFTER INSERT ON knowledge_points
WHEN NEW.category_id IS NOT NULL
BEGIN
    UPDATE course_categories SET knowledge_revision=knowledge_revision+1
    WHERE category_id=NEW.category_id;
END;
