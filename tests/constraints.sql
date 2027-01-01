-- Each inner block rolls back only the intended constraint violation.
DO $$
BEGIN
    BEGIN
        INSERT INTO source.customers VALUES ('C1');
        RAISE EXCEPTION 'duplicate buyer accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO source.refunds VALUES ('X', 'unknown', 1, 'pending', now());
        RAISE EXCEPTION 'unknown payment accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE source.refunds SET amount = -1 WHERE refund_id = 'F6';
        RAISE EXCEPTION 'negative return accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE source.payment_attempts SET status = 'invalid' WHERE attempt_id = 'A2';
        RAISE EXCEPTION 'invalid status accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE source.payment_attempts SET status = 'captured' WHERE attempt_id = 'A0';
        RAISE EXCEPTION 'second capture accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO source.settlement_items VALUES ('S1', 'P8', 0);
        RAISE EXCEPTION 'second allocation accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO source.bank_transactions VALUES ('BX', 'S8', 1, now());
        RAISE EXCEPTION 'second deposit accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
END $$;
