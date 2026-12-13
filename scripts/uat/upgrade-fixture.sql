BEGIN;
INSERT INTO iam_user (email, nickname, password_hash)
VALUES ('upgrade@example.test', '迁移测试', 'fixture') RETURNING id AS uid \gset
INSERT INTO iam_user_role SELECT :uid, id FROM iam_role WHERE code IN ('bd', 'finance');
INSERT INTO finance_project (name, owner_id) VALUES ('升级前项目', :uid) RETURNING id AS pid \gset
INSERT INTO finance_request (application_no, project_id, applicant_id, creator_name,
                             currency, amount, method, payee_info, state)
VALUES ('upgrade-1', :pid, :uid, '测试', 'USD', 12.34, 'Bank', 'fixture', 'paid');
INSERT INTO finance_paid_payment (application_no, project_id, applicant_id, creator_name,
                                  currency, amount, method, recorded_by, paid_at)
SELECT application_no, project_id, applicant_id, creator_name, currency, amount, method, :uid, now()
FROM finance_request WHERE application_no = 'upgrade-1';
COMMIT;
