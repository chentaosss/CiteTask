-- 由 flask seed-demo 在一个事务中执行。两份随机密码的 Werkzeug 哈希由命令绑定到事务，
-- 不需要在此文件放明文密码或可复用的账号凭据。课程内容全部为模拟数据。
DO $seed$
DECLARE
    owner_id integer;
    report_task integer;
    delivery_task integer;
BEGIN
    -- 并发初始化也只允许首个空库事务写入。已有用户的库一律保持原样。
    LOCK TABLE public.users IN SHARE ROW EXCLUSIVE MODE;
    IF EXISTS (SELECT FROM public.users) THEN
        RETURN;
    END IF;
    IF current_setting('course.demo_hash', true) IS NULL
       OR current_setting('course.guest_hash', true) IS NULL THEN
        RAISE EXCEPTION 'Run flask seed-demo to supply password hashes';
    END IF;

    INSERT INTO public.users (username, password_hash)
    VALUES ('demo', current_setting('course.demo_hash')) RETURNING id INTO owner_id;
    INSERT INTO public.users (username, password_hash)
    VALUES ('guest', current_setting('course.guest_hash'));

    -- 一个数组元素对应一个原文段落。正文和片段都从这六份资料生成。
    WITH samples(title, paragraphs) AS (
        VALUES
        ('报告要求', ARRAY[
            '报告封面应注明课程名称、班级、学号和姓名。',
            '正文前须有100～200字摘要。',
            '正文不少于3000字，附录不计入正文篇幅。',
            '参考文献至少列出5篇，其中外文文献不少于2篇。',
            '正文中的插图应在图下方标明图号和图名。'
        ]),
        ('中期检查通知', ARRAY[
            '材料上传截止时间为6月12日18:00。',
            '现场汇报限时5分钟，随后交流3分钟。',
            '检查地点为实验楼302室，按学号顺序入场。',
            '本次检查允许使用录屏代替现场操作。',
            '进度摘要应写300～500字，说明已完成功能和遗留问题。'
        ]),
        ('期末答辩通知', ARRAY[
            '材料上传截止时间为6月21日18:00。',
            '现场汇报限时8分钟，随后交流5分钟。',
            '答辩地点为实验楼203室，按抽签顺序入场。',
            '必须现场操作系统，不允许使用录屏代替现场操作。',
            '答辩安排在6月23日上午9点，迟到者排在最后。'
        ]),
        ('项目交付清单', ARRAY[
            '项目源码与数据库初始化脚本一并打包为 ZIP 文件。',
            '压缩包命名格式为“学号_姓名_项目名”。',
            '提交物中不得包含真实密码、令牌或私钥。',
            '部署说明需列出软件版本、安装步骤及启动命令。',
            '课程设计报告以 PDF 格式提交，无需提交纸质版。'
        ]),
        ('数据库实验指导', ARRAY[
            '实验报告中每条查询均需附执行结果截图。',
            '数据库备份应保留最近7天的副本。',
            '实验报告以纸质版提交，封面注明实验编号。',
            '数据库实验报告提交截止时间为6月21日12:00。',
            '数据库实验的查询结果最多展示100条记录。'
        ]),
        ('评分细则', ARRAY[
            '课程总评中，系统实现占50%，课程设计报告占30%，期末答辩占20%。',
            '迟交一天扣5分，累计最多扣20分。',
            '未标注来源而照搬他人成果者，成绩记零分。',
            '系统实现评分中，数据库设计占20%，功能完整性占80%。',
            '答辩评分只考查现场演示和问题回答，不考查幻灯片美观程度。'
        ])
    ), added AS (
        INSERT INTO public.documents (user_id, title, body)
        SELECT owner_id, title, array_to_string(paragraphs, E'\n\n') FROM samples
        RETURNING id, body
    )
    INSERT INTO public.chunks (document_id, position, content)
    SELECT added.id, part.pos, part.content
    FROM added CROSS JOIN LATERAL
        unnest(string_to_array(added.body, E'\n\n')) WITH ORDINALITY AS part(content, pos);

    INSERT INTO public.tasks (user_id, title, completed) VALUES
        (owner_id, '整理资料目录', true),
        (owner_id, '核对答辩地点', false);
    INSERT INTO public.tasks (user_id, title, due_date)
    VALUES (owner_id, '撰写课程设计报告', CURRENT_DATE + 3) RETURNING id INTO report_task;
    INSERT INTO public.tasks (user_id, title, due_date)
    VALUES (owner_id, '检查交付压缩包', CURRENT_DATE + 7) RETURNING id INTO delivery_task;

    INSERT INTO public.task_sources (task_id, chunk_id, document_title, chunk_position)
    SELECT plan.task_id, c.id, d.title, c.position
    FROM (VALUES (report_task, '报告要求', 2), (report_task, '报告要求', 3),
                 (delivery_task, '项目交付清单', 1)) AS plan(task_id, title, pos)
    JOIN public.documents d ON d.user_id = owner_id AND d.title = plan.title
    JOIN public.chunks c ON c.document_id = d.id AND c.position = plan.pos
    ORDER BY plan.task_id, plan.pos;

    INSERT INTO public.memories (user_id, preference_key, value, enabled) VALUES
        (owner_id, 'answer_detail', 'brief', true),
        (owner_id, 'answer_order', 'tasks_first', false);
    PERFORM set_config('course.seeded', 'yes', true);
END
$seed$;
