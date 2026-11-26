-- =====================================================================
-- Жүйенің негізгі сұраулары
-- Іске қосу: psql -d lung_monitoring -f queries.sql
-- =====================================================================

-- Q1. Рентгенологтың тексеру кезегі (FR-06, UC-09):
-- «Тексеру қажет» күйіндегі нәтижелер, сенімділігі ең төменінен бастап
SELECT r.id                               AS result_id,
       p.last_name || ' ' || p.first_name AS patient,
       r.confidence,
       mv.threshold,
       string_agg(pa.name_kk || ' ' || rf.probability, ', ' ORDER BY rf.probability DESC) AS findings,
       r.created_at
FROM ai_results r
JOIN result_statuses rs ON rs.id = r.status_id
JOIN studies s          ON s.id = r.study_id
JOIN patients p         ON p.id = s.patient_id
JOIN model_versions mv  ON mv.id = r.model_version_id
LEFT JOIN result_findings rf ON rf.result_id = r.id
LEFT JOIN pathologies pa     ON pa.id = rf.pathology_id
WHERE rs.code = 'needs_review'
GROUP BY r.id, p.last_name, p.first_name, r.confidence, mv.threshold, r.created_at
ORDER BY r.confidence ASC;

-- Q2. Пациенттің динамикасы ЖСН бойынша (FR-10, UC-10):
-- барлық зерттеулер уақыт ретімен және әр патологияның ықтималдығы
SELECT s.uploaded_at::date AS study_date,
       pa.name_kk          AS pathology,
       rf.probability,
       rs.name_kk          AS status
FROM patients p
JOIN studies s          ON s.patient_id = p.id
JOIN ai_results r       ON r.study_id = s.id
JOIN result_statuses rs ON rs.id = r.status_id
JOIN result_findings rf ON rf.result_id = r.id
JOIN pathologies pa     ON pa.id = rf.pathology_id
WHERE p.iin = '650314300123'
ORDER BY pa.name_kk, s.uploaded_at;

-- Q3. Емдеуші дәрігердің пациенттері және соңғы зерттеудің күйі (FR-08, UC-05):
-- «Тексеру қажет» нәтижелердің патологиялары дәрігерге көрсетілмейді
SELECT p.last_name || ' ' || p.first_name AS patient,
       last_s.uploaded_at                  AS last_study,
       COALESCE(rs.name_kk, 'Талдануда')   AS status,
       CASE WHEN r.id IS NULL                THEN 'Нәтиже әлі дайын емес'
            WHEN rs.code = 'needs_review'    THEN 'Рентгенологтың тексеруінде'
            ELSE COALESCE((SELECT string_agg(pa.name_kk, ', ')
                           FROM result_findings rf JOIN pathologies pa ON pa.id = rf.pathology_id
                           WHERE rf.result_id = r.id AND rf.probability >= 0.5),
                          'Айқын патология белгілері жоқ')
       END                                 AS findings_shown
FROM patients p
JOIN LATERAL (SELECT * FROM studies s WHERE s.patient_id = p.id
              ORDER BY s.uploaded_at DESC LIMIT 1) last_s ON TRUE
LEFT JOIN ai_results r       ON r.study_id = last_s.id
LEFT JOIN result_statuses rs ON rs.id = r.status_id
WHERE p.attending_doctor_id = 5
ORDER BY last_s.uploaded_at DESC;

-- Q4. Дәрігердің оқылмаған хабарламалары, шұғылдары бірінші (FR-11, UC-12)
SELECT n.id, u.full_name AS doctor, n.message, n.created_at,
       bool_or(pa.is_urgent) AS is_urgent
FROM notifications n
JOIN users u                 ON u.id = n.user_id
LEFT JOIN result_findings rf ON rf.result_id = n.result_id
LEFT JOIN pathologies pa     ON pa.id = rf.pathology_id
WHERE n.read_at IS NULL
GROUP BY n.id, u.full_name, n.message, n.created_at
ORDER BY is_urgent DESC, n.created_at;

-- Q5. Статистика тақтасы: ай бойынша зерттеулер, растау/түзету үлесі,
-- тексерудің орташа уақыты (FR-15, UC-15)
SELECT date_trunc('month', s.uploaded_at)::date                  AS month,
       count(*)                                                    AS studies,
       count(*) FILTER (WHERE rs.code = 'needs_review')            AS waiting_review,
       count(rv.id) FILTER (WHERE rv.decision = 'confirmed')       AS confirmed,
       count(rv.id) FILTER (WHERE rv.decision = 'corrected')       AS corrected,
       round(avg(EXTRACT(EPOCH FROM rv.reviewed_at - r.created_at) / 60)::numeric, 1)
                                                                   AS avg_review_min
FROM studies s
LEFT JOIN ai_results r       ON r.study_id = s.id
LEFT JOIN result_statuses rs ON rs.id = r.status_id
LEFT JOIN reviews rv         ON rv.result_id = r.id
GROUP BY month
ORDER BY month;

-- Q6. Модельдің әр нұсқасы бойынша сенімсіз нәтижелердің үлесі
-- (шекті мәнді баптау туралы шешім қабылдау үшін, ADR-04)
SELECT mv.version,
       mv.threshold,
       count(r.id)                                          AS results,
       count(r.id) FILTER (WHERE r.confidence < mv.threshold) AS uncertain,
       round(100.0 * count(r.id) FILTER (WHERE r.confidence < mv.threshold)
             / NULLIF(count(r.id), 0), 1)                   AS uncertain_pct
FROM model_versions mv
LEFT JOIN ai_results r ON r.model_version_id = mv.id
GROUP BY mv.id, mv.version, mv.threshold
ORDER BY mv.version;

-- Q7. Әрекеттер журналы: пайдаланушы мен кезең бойынша сүзгі (FR-14, UC-14)
SELECT a.created_at, u.full_name, u.role, a.action,
       p.last_name AS patient, a.details
FROM audit_log a
JOIN users u         ON u.id = a.user_id
LEFT JOIN patients p ON p.id = a.patient_id
WHERE a.created_at BETWEEN '2026-11-13' AND '2026-11-14 23:59'
ORDER BY a.created_at;

-- Q8. Журналды өзгертуге тыйым салынғанын тексеру (қате беруі тиіс)
-- UPDATE audit_log SET details = 'өзгерту' WHERE id = 1;
