import os
import pymongo
from dotenv import load_dotenv

# Load env in case we run this standalone
load_dotenv(".env") 

# Direct import if running from back-end root, or adjust path
try:
    from app.db import get_leads_collection, get_emails_collection, get_campaigns_collection, get_database
except ImportError:
    # Fallback for running script directly inside app/scripts
    import sys
    sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))
    from app.db import get_leads_collection, get_emails_collection, get_campaigns_collection, get_database

def create_indexes():
    print("Creating indexes...")
    
    # LEADS
    leads = get_leads_collection()
    # url should be unique to prevent duplicates
    # B11: a URL is unique per org + campaign, not globally, so two orgs (or two
    # campaigns) can hold the same person. Drop the old global index if present.
    if "url_1" in leads.index_information():
        leads.drop_index("url_1")
    leads.create_index([("org_id", 1), ("campaign_id", 1), ("url", 1)], unique=True,
                       partialFilterExpression={"url": {"$type": "string"}})
    leads.create_index([("org_id", 1), ("id", 1)])
    # indexes for querying
    leads.create_index("email")
    leads.create_index("campaign_id")
    leads.create_index("status")
    # Compound index for campaign-agnostic pipeline speed
    leads.create_index([("org_id", 1), ("campaign_id", 1), ("status", 1)])
    leads.create_index("final_score")
    print(" Leads indexes created.")

    # EMAILS
    emails = get_emails_collection()
    emails.create_index("lead_id")
    emails.create_index([("org_id", 1), ("lead_id", 1)])
    emails.create_index("campaign_id")
    emails.create_index("provider_msg_id")
    emails.create_index([("org_id", 1), ("provider", 1), ("provider_msg_id", 1)])
    emails.create_index([("org_id", 1), ("lead_id", 1), ("thread_id", 1), ("created_at", -1)])
    print(" Emails indexes created.")

    # OUTBOUND MESSAGES (sequences; sent by outreach-engine, which creates the same indexes)
    om = get_database()["outbound_messages"]
    om.create_index("id", unique=True)
    om.create_index([("org_id", 1), ("campaign_id", 1), ("lead_id", 1), ("step", 1)], unique=True)
    om.create_index([("status", 1), ("send_after", 1)])
    # the reply poller scans recent Gmail threads
    om.create_index([("status", 1), ("thread_id", 1), ("sent_at", -1)])

    # public contact form: deleted 12 months after arrival (privacy policy)
    cr = get_database()["contact_requests"]
    cr.create_index("created_at", expireAfterSeconds=365 * 24 * 3600)

    # connected Gmail mailboxes: one per address per org
    mb = get_database()["mailboxes"]
    mb.create_index("id", unique=True)
    mb.create_index([("org_id", 1), ("email", 1), ("provider", 1)], unique=True)
    print(" Outbound message indexes created.")

    # CAMPAIGNS
    campaigns = get_campaigns_collection()
    campaigns.create_index("id", unique=True)
    print(" Campaigns indexes created.")

    # ORGANIZATIONS
    orgs = get_database()["organizations"]
    orgs.create_index("owner_id")
    print(" Organizations indexes created.")

    # INVITES
    invites = get_database()["org_invites"]
    invites.create_index([("email", pymongo.ASCENDING), ("status", pymongo.ASCENDING)])
    invites.create_index("token", unique=True)
    print(" Invites indexes created.")

    # BEHAVIORAL: Template Performance
    tp = get_database()["template_performance"]
    tp.create_index([("org_id", 1), ("campaign_id", 1)])
    tp.create_index("template_variant")
    print(" Template Performance indexes created.")

    # BEHAVIORAL: Send Profiles
    sp = get_database()["org_send_profiles"]
    sp.create_index("org_id", unique=True)
    print(" Send Profiles indexes created.")

    # BEHAVIORAL: Signal Weights
    sw = get_database()["signal_weights"]
    sw.create_index([("org_id", 1), ("signal_type", 1)])
    print(" Signal Weights indexes created.")

    # Phase 3: Learning & Reinforcement
    lu = get_database()["learning_updates"]
    lu.create_index([("org_id", 1), ("timestamp", -1)])
    print(" Learning Updates indexes created.")

    # Phase 3: Model Registry
    mr = get_database()["model_registry"]
    # B9: documents are keyed by org_id; they have no model_id
    if "model_id_1" in mr.index_information():
        mr.drop_index("model_id_1")
    mr.create_index("org_id", unique=True)
    print(" Model Registry indexes created.")

    # Phase 3: Campaign Audit Logs
    cal = get_database()["campaign_audit_logs"]
    cal.create_index([("campaign_id", 1), ("timestamp", -1)])
    print(" Campaign Audit Logs indexes created.")

    # Phase 2: discovery jobs and the candidates they find
    jobs = get_database()["jobs"]
    jobs.create_index("id", unique=True)
    jobs.create_index([("org_id", 1), ("campaign_id", 1), ("type", 1), ("created_at", -1)])
    cands = get_database()["lead_candidates"]
    cands.create_index([("org_id", 1), ("job_id", 1), ("id", 1)], unique=True)
    cands.create_index([("org_id", 1), ("campaign_id", 1), ("job_id", 1), ("status", 1)])
    print(" Discovery job indexes created.")

    # Phases 3-5: outreach settings, suppressions, meetings, analytics events
    db = get_database()
    db["outreach_settings"].create_index("org_id", unique=True)
    db["outreach_settings"].create_index("booking_webhook_id", sparse=True)
    db["suppressions"].create_index([("org_id", 1), ("email", 1)], unique=True)
    db["meetings"].create_index("id", unique=True)
    db["meetings"].create_index([("org_id", 1), ("external_id", 1)], sparse=True)
    db["meetings"].create_index([("org_id", 1), ("status", 1), ("start_time", 1)])
    db["events"].create_index([("org_id", 1), ("at", -1)])
    db["events"].create_index([("org_id", 1), ("campaign_id", 1), ("type", 1)])
    db["events"].create_index([("org_id", 1), ("dedupe_key", 1)], unique=True,
                              partialFilterExpression={"dedupe_key": {"$type": "string"}})
    # daily maintenance: expired sessions, old events and audit rows, error groups
    db["sessions"].create_index("refresh_token_hash")
    db["sessions"].create_index("expires_at")
    db["events"].create_index("at")
    db["audit_logs"].create_index("timestamp")
    db["org_usage"].create_index("created_at")
    db["error_reports"].create_index("alerted_at")
    db["emails"].create_index([("org_id", 1), ("direction", 1), ("created_at", -1)])
    print(" Outreach, meetings and events indexes created.")

    print("Done.")

if __name__ == "__main__":
    create_indexes()
