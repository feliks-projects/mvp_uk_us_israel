CREATE INDEX IF NOT EXISTS appointment_customer_status ON appointments(customer,status);
CREATE INDEX IF NOT EXISTS appointment_expired_hold ON appointments(hold_until) WHERE status='pending' AND hold_until IS NOT NULL;
CREATE INDEX IF NOT EXISTS services_account ON services(account,id);
CREATE INDEX IF NOT EXISTS blocks_account_start ON blocks(account,start);
CREATE INDEX IF NOT EXISTS sources_account ON sources(account,id);
CREATE INDEX IF NOT EXISTS customers_account_name ON customers(account,name);
