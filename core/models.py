"""Database Models (21 Required Tables) for HTD SEO AI Command Center V4.
Includes:
- `crawled_pages.body_text` for checking near-duplication against published website articles.
- `article_drafts.wp_theme_renders_h1` for modeling WordPress theme H1 rendering accurately.
- `article_drafts.staged_update_diff` & `update_review_status` for safe `ACTION: UPDATE` workflow without creating duplicate posts.
- `article_drafts.mock_post_id` vs `wp_post_id` separation.
"""
from typing import Dict, List

REQUIRED_TABLES: List[str] = [
    "growth_baselines", "growth_experiments", "growth_comparisons",
    "distribution_channels", "distribution_campaigns", "distribution_items", "distribution_receipts", "distribution_attribution_snapshots",
    "ai_search_observations", "ai_search_proposals",
    "keyword_intelligence_runs", "keyword_editorial_roadmaps",
    "category_snapshots", "category_proposals", "category_approvals", "category_deployments",
    "agent_requests",
    "agent_steps",
    "websites",
    "integration_settings",
    "sync_runs",
    "sitemap_urls",
    "crawled_pages",
    "crawl_issues",
    "gsc_daily_metrics",
    "gsc_queries",
    "ga4_landing_metrics",
    "content_master",
    "products",
    "product_facts",
    "keyword_url_matches",
    "opportunities",
    "seo_tasks",
    "seo_review_jobs",
    "ai_briefs",
    "article_drafts",
    "article_versions",
    "internal_link_suggestions",
    "wordpress_posts",
    "audit_logs",
    # Phase 3 — Workflow Engine tables
    "workflow_jobs",
    "approval_queue",
    "token_usage_log",
    # Phase 6 — Advanced 15-Layer QA Pipeline tables
    "competitor_audit_runs",
    "serp_search_cache",
    "content_optimization_runs",
    "autonomous_plan_runs",
    "autonomous_plan_items",
    "human_wp_deliveries",
    "agent_wp_deliveries",
    "agent_draft_grants",
    "automation_runtime",
    "automation_leases",
    "automation_schedules",
    "sync_watermarks",
    "sync_day_coverage",
    "source_daily_metrics",
    "independent_reviews",
    "qa_review_parts",
    "qa_evaluations",
    "qa_layer_results",
    "qa_issues",
]

DDL_STATEMENTS: Dict[str, str] = {
    "seo_review_jobs": """CREATE TABLE IF NOT EXISTS seo_review_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_url TEXT NOT NULL DEFAULT '', primary_keyword TEXT NOT NULL DEFAULT '',
        mode TEXT NOT NULL DEFAULT 'UPDATE', status TEXT NOT NULL DEFAULT 'Review',
        review_summary_json TEXT NOT NULL DEFAULT '{}',
        original_sha256 TEXT NOT NULL, revised_sha256 TEXT NOT NULL,
        reviewer TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );""",
    "growth_baselines": """CREATE TABLE IF NOT EXISTS growth_baselines (
        id TEXT PRIMARY KEY, scope TEXT NOT NULL, payload_json TEXT NOT NULL, created_at TEXT NOT NULL);""",
    "growth_experiments": """CREATE TABLE IF NOT EXISTS growth_experiments (
        id TEXT PRIMARY KEY, baseline_id TEXT NOT NULL REFERENCES growth_baselines(id),
        binding_json TEXT NOT NULL, state TEXT NOT NULL, approval_json TEXT NOT NULL DEFAULT '{}',
        receipt_json TEXT NOT NULL DEFAULT '{}', outcome_json TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL);""",
    "growth_comparisons": """CREATE TABLE IF NOT EXISTS growth_comparisons (
        id TEXT PRIMARY KEY, before_id TEXT NOT NULL REFERENCES growth_baselines(id),
        after_id TEXT NOT NULL REFERENCES growth_baselines(id), report_json TEXT NOT NULL, created_at TEXT NOT NULL);""",

    "distribution_channels": """
        CREATE TABLE IF NOT EXISTS distribution_channels (
            id TEXT PRIMARY KEY, channel TEXT NOT NULL, account TEXT NOT NULL,
            status TEXT NOT NULL, data_mode TEXT NOT NULL, capability_json TEXT NOT NULL,
            secret_ref TEXT, expires_at TEXT, updated_at TEXT NOT NULL,
            UNIQUE(channel,account)
        );
    """,
    "distribution_campaigns": """
        CREATE TABLE IF NOT EXISTS distribution_campaigns (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, source_url TEXT NOT NULL,
            destination_url TEXT NOT NULL, data_label TEXT NOT NULL,
            evidence_hash TEXT NOT NULL, evidence_json TEXT NOT NULL,
            horizon INTEGER NOT NULL, start_date TEXT NOT NULL, plan_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """,
    "distribution_items": """
        CREATE TABLE IF NOT EXISTS distribution_items (
            id TEXT PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES distribution_campaigns(id),
            channel TEXT NOT NULL, account TEXT, connection_id TEXT REFERENCES distribution_channels(id),
            content_hash TEXT NOT NULL, payload_json TEXT NOT NULL, destination_url TEXT NOT NULL,
            scheduled_at TEXT NOT NULL, metadata_json TEXT NOT NULL, state TEXT NOT NULL,
            qa_json TEXT NOT NULL DEFAULT '{}', approval_json TEXT NOT NULL DEFAULT '{}',
            history_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "distribution_receipts": """
        CREATE TABLE IF NOT EXISTS distribution_receipts (
            id TEXT PRIMARY KEY, item_id TEXT NOT NULL UNIQUE REFERENCES distribution_items(id),
            status TEXT NOT NULL, data_mode TEXT NOT NULL, external_id TEXT,
            receipt_json TEXT NOT NULL DEFAULT '{}', error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "distribution_attribution_snapshots": """
        CREATE TABLE IF NOT EXISTS distribution_attribution_snapshots (
            id TEXT PRIMARY KEY, property_id TEXT NOT NULL, data_label TEXT NOT NULL,
            start_date TEXT NOT NULL, end_date TEXT NOT NULL, report_json TEXT NOT NULL,
            captured_at TEXT NOT NULL, created_at TEXT NOT NULL
        );
    """,
    "ai_search_observations": """
        CREATE TABLE IF NOT EXISTS ai_search_observations (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, query TEXT NOT NULL,
            data_label TEXT NOT NULL, observed_at TEXT NOT NULL, expires_at TEXT,
            evidence_hash TEXT NOT NULL, observation_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """,
    "ai_search_proposals": """
        CREATE TABLE IF NOT EXISTS ai_search_proposals (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, query TEXT NOT NULL, data_label TEXT NOT NULL,
            keyword_run_id TEXT NOT NULL REFERENCES keyword_intelligence_runs(id),
            category_snapshot_id INTEGER REFERENCES category_snapshots(id),
            category_proposal_id TEXT REFERENCES category_proposals(id),
            content_hash TEXT NOT NULL, evidence_hash TEXT NOT NULL, proposal_hash TEXT NOT NULL,
            html_content TEXT NOT NULL, brief_json TEXT NOT NULL, evidence_json TEXT NOT NULL,
            state TEXT NOT NULL, qa_json TEXT NOT NULL DEFAULT '{}', history_json TEXT NOT NULL DEFAULT '[]',
            actor TEXT, approved_hash TEXT, approval_expires_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "keyword_intelligence_runs": """
        CREATE TABLE IF NOT EXISTS keyword_intelligence_runs (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, data_label TEXT NOT NULL,
            rules_version TEXT NOT NULL, input_hash TEXT NOT NULL,
            report_json TEXT NOT NULL, created_at TEXT NOT NULL,
            UNIQUE(scope,data_label,rules_version,input_hash)
        );
    """,
    "keyword_editorial_roadmaps": """
        CREATE TABLE IF NOT EXISTS keyword_editorial_roadmaps (
            id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES keyword_intelligence_runs(id),
            horizon INTEGER NOT NULL, start_date TEXT NOT NULL, plan_hash TEXT NOT NULL,
            plan_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'DRAFT',
            actor TEXT, approved_hash TEXT, expires_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            UNIQUE(run_id,horizon,start_date,plan_hash)
        );
    """,
    "category_snapshots": """
        CREATE TABLE IF NOT EXISTS category_snapshots (
            id INTEGER PRIMARY KEY, url TEXT NOT NULL, term_id INTEGER,
            status TEXT NOT NULL, data_mode TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
            snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
    """,
    "category_proposals": """
        CREATE TABLE IF NOT EXISTS category_proposals (
            id TEXT PRIMARY KEY, snapshot_id INTEGER NOT NULL REFERENCES category_snapshots(id),
            scope TEXT NOT NULL, state TEXT NOT NULL, proposal_hash TEXT NOT NULL,
            changes_json TEXT NOT NULL, evidence_json TEXT NOT NULL, evidence_hash TEXT NOT NULL,
            recommendations_json TEXT NOT NULL, qa_json TEXT NOT NULL DEFAULT '{}',
            history_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "category_approvals": """
        CREATE TABLE IF NOT EXISTS category_approvals (
            id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES category_proposals(id),
            actor TEXT NOT NULL, term_id INTEGER NOT NULL, field TEXT NOT NULL,
            value_hash TEXT NOT NULL, proposal_hash TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
            scope TEXT NOT NULL, expires_at TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
        );
    """,
    "category_deployments": """
        CREATE TABLE IF NOT EXISTS category_deployments (
            id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES category_proposals(id),
            scope TEXT NOT NULL, status TEXT NOT NULL, data_mode TEXT NOT NULL,
            fields_json TEXT NOT NULL, before_snapshot_id INTEGER NOT NULL REFERENCES category_snapshots(id),
            after_snapshot_id INTEGER REFERENCES category_snapshots(id), receipt_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "agent_wp_deliveries": """
        CREATE TABLE IF NOT EXISTS agent_wp_deliveries (
            delivery_key TEXT PRIMARY KEY, draft_id INTEGER NOT NULL REFERENCES article_drafts(id),
            status TEXT NOT NULL, remote_id INTEGER, delivery_type TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '', reconcile_checks INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "agent_draft_grants": """
        CREATE TABLE IF NOT EXISTS agent_draft_grants (
            draft_id INTEGER NOT NULL REFERENCES article_drafts(id), policy_id TEXT NOT NULL,
            binding_json TEXT NOT NULL, created_at TEXT NOT NULL,
            PRIMARY KEY (draft_id, policy_id)
        );
    """,
    "agent_requests": """
        CREATE TABLE IF NOT EXISTS agent_requests (
            request_id TEXT PRIMARY KEY, user_request TEXT NOT NULL,
            status TEXT NOT NULL, context_json TEXT NOT NULL DEFAULT '{}',
            plan_json TEXT NOT NULL DEFAULT '{}', plan_hash TEXT NOT NULL DEFAULT '',
            analysis_job_id TEXT NOT NULL, error TEXT NOT NULL DEFAULT '',
            approved_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "agent_steps": """
        CREATE TABLE IF NOT EXISTS agent_steps (
            request_id TEXT NOT NULL REFERENCES agent_requests(request_id),
            step_number INTEGER NOT NULL, job_id TEXT NOT NULL UNIQUE,
            PRIMARY KEY(request_id, step_number)
        );
    """,
    "qa_review_parts": """
        CREATE TABLE IF NOT EXISTS qa_review_parts (
            part_key TEXT PRIMARY KEY, review_key TEXT NOT NULL, content_hash TEXT NOT NULL,
            evidence_hash TEXT NOT NULL, model_name TEXT NOT NULL, status TEXT NOT NULL,
            response_json TEXT NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0,
            retry_after TEXT NOT NULL DEFAULT '', expires_at TEXT NOT NULL DEFAULT '',
            reservation_id INTEGER, updated_at TEXT NOT NULL
        );
    """,
    "websites": """
        CREATE TABLE IF NOT EXISTS websites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            domain TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            sitemap_url TEXT,
            wp_base_url TEXT,
            gsc_property TEXT,
            ga4_property_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "integration_settings": """
        CREATE TABLE IF NOT EXISTS integration_settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            service_name TEXT NOT NULL UNIQUE,
            status TEXT DEFAULT 'DISCONNECTED',
            data_mode TEXT DEFAULT 'SNAPSHOT',
            config_json TEXT DEFAULT '{}',
            last_tested_at TEXT,
            last_error TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "sync_runs": """
        CREATE TABLE IF NOT EXISTS sync_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            sync_type TEXT NOT NULL,
            source_name TEXT NOT NULL,
            data_label TEXT DEFAULT 'SNAPSHOT',
            status TEXT NOT NULL,
            records_processed INTEGER DEFAULT 0,
            records_inserted INTEGER DEFAULT 0,
            records_updated INTEGER DEFAULT 0,
            error_details TEXT,
            started_at TEXT DEFAULT CURRENT_TIMESTAMP,
            finished_at TEXT
        );
    """,
    "sitemap_urls": """
        CREATE TABLE IF NOT EXISTS sitemap_urls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            url TEXT NOT NULL UNIQUE,
            normalized_url TEXT NOT NULL,
            canonical_path TEXT NOT NULL,
            sitemap_source TEXT DEFAULT 'sitemap_snapshot.md',
            url_type TEXT DEFAULT 'post',
            image_count INTEGER DEFAULT 0,
            lastmod TEXT,
            is_active INTEGER DEFAULT 1,
            discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "crawled_pages": """
        CREATE TABLE IF NOT EXISTS crawled_pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            url TEXT NOT NULL UNIQUE,
            normalized_url TEXT NOT NULL,
            canonical_path TEXT NOT NULL,
            http_status INTEGER DEFAULT 200,
            redirect_chain_json TEXT DEFAULT '[]',
            final_url TEXT,
            canonical_url TEXT,
            robots_meta TEXT DEFAULT '',
            x_robots_tag TEXT DEFAULT '',
            in_sitemap INTEGER DEFAULT 1,
            title TEXT DEFAULT '',
            meta_description TEXT DEFAULT '',
            h1 TEXT DEFAULT '',
            h2_json TEXT DEFAULT '[]',
            h3_json TEXT DEFAULT '[]',
            body_text TEXT DEFAULT '',
            word_count INTEGER DEFAULT 0,
            language TEXT DEFAULT 'vi',
            image_count INTEGER DEFAULT 0,
            missing_alt_count INTEGER DEFAULT 0,
            internal_links_out INTEGER DEFAULT 0,
            internal_links_in INTEGER DEFAULT 0,
            external_links_out INTEGER DEFAULT 0,
            broken_links_count INTEGER DEFAULT 0,
            click_depth INTEGER DEFAULT 1,
            technical_indexability TEXT DEFAULT 'INDEXABLE_TECH_CHECK',
            gsc_index_status TEXT DEFAULT 'NOT_INSPECTED',
            gsc_last_inspected_at TEXT,
            psi_mobile_score INTEGER,
            psi_desktop_score INTEGER,
            psi_data_source TEXT,
            content_hash TEXT,
            crawled_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "crawl_issues": """
        CREATE TABLE IF NOT EXISTS crawl_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            page_url TEXT NOT NULL,
            issue_code TEXT NOT NULL,
            severity TEXT NOT NULL,
            issue_type TEXT NOT NULL,
            description TEXT NOT NULL,
            evidence TEXT NOT NULL,
            recommended_fix TEXT NOT NULL,
            status TEXT DEFAULT 'OPEN',
            detected_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(page_url, issue_code)
        );
    """,
    "gsc_daily_metrics": """
        CREATE TABLE IF NOT EXISTS gsc_daily_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            metric_date TEXT NOT NULL,
            page_url TEXT NOT NULL,
            canonical_path TEXT NOT NULL,
            device TEXT DEFAULT 'ALL',
            country TEXT DEFAULT 'VNM',
            search_type TEXT DEFAULT 'web',
            clicks INTEGER DEFAULT 0,
            impressions INTEGER DEFAULT 0,
            ctr REAL DEFAULT 0.0,
            average_position REAL DEFAULT 0.0,
            data_label TEXT DEFAULT 'DEMO',
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(metric_date, page_url, device, search_type)
        );
    """,
    "gsc_queries": """
        CREATE TABLE IF NOT EXISTS gsc_queries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            date_range_start TEXT NOT NULL,
            date_range_end TEXT NOT NULL,
            query TEXT NOT NULL,
            page_url TEXT NOT NULL,
            canonical_path TEXT NOT NULL,
            clicks INTEGER DEFAULT 0,
            impressions INTEGER DEFAULT 0,
            ctr REAL DEFAULT 0.0,
            average_position REAL DEFAULT 0.0,
            position_bucket TEXT DEFAULT '21+',
            data_label TEXT DEFAULT 'DEMO',
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(date_range_start, date_range_end, query, page_url)
        );
    """,
    "ga4_landing_metrics": """
        CREATE TABLE IF NOT EXISTS ga4_landing_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            date_range_start TEXT NOT NULL,
            date_range_end TEXT NOT NULL,
            landing_page_path TEXT NOT NULL,
            canonical_path TEXT NOT NULL,
            channel_group TEXT DEFAULT 'Organic Search',
            sessions INTEGER DEFAULT 0,
            engaged_sessions INTEGER DEFAULT 0,
            engagement_rate REAL DEFAULT 0.0,
            key_events INTEGER DEFAULT 0,
            data_label TEXT DEFAULT 'DEMO',
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(date_range_start, date_range_end, landing_page_path, channel_group)
        );
    """,
    "content_master": """
        CREATE TABLE IF NOT EXISTS content_master (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            stt INTEGER NOT NULL UNIQUE,
            wp_category TEXT NOT NULL,
            seo_cluster TEXT NOT NULL,
            primary_keyword TEXT NOT NULL,
            normalized_keyword TEXT NOT NULL,
            search_intent TEXT NOT NULL,
            content_angle TEXT,
            priority TEXT NOT NULL,
            short_command TEXT,
            detailed_prompt TEXT,
            excel_status TEXT DEFAULT 'Chưa viết',
            published_url_excel TEXT,
            notes TEXT,
            source_file TEXT NOT NULL,
            source_sheet TEXT NOT NULL,
            source_row INTEGER NOT NULL,
            user_verified INTEGER DEFAULT 0,
            imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "products": """
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_code TEXT NOT NULL UNIQUE,
            product_name TEXT NOT NULL,
            product_group TEXT NOT NULL,
            cpu TEXT,
            ram_rom TEXT,
            ch_play_sim_4g TEXT,
            independent_gps TEXT,
            hdmi_out TEXT,
            camera_adas TEXT,
            vehicle_connection TEXT,
            warranty TEXT,
            promotion_gift TEXT,
            product_url TEXT,
            summary_notes TEXT,
            source_file TEXT NOT NULL,
            source_sheet TEXT NOT NULL,
            last_imported_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "product_facts": """
        CREATE TABLE IF NOT EXISTS product_facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id INTEGER,
            product_code TEXT NOT NULL,
            fact_category TEXT NOT NULL,
            attribute_name TEXT NOT NULL,
            attribute_value TEXT NOT NULL,
            source_file TEXT NOT NULL,
            sheet_name TEXT NOT NULL,
            cell_or_range TEXT NOT NULL,
            verification_status TEXT DEFAULT 'VERIFIED',
            last_imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(product_code, sheet_name, cell_or_range, attribute_name)
        );
    """,
    "keyword_url_matches": """
        CREATE TABLE IF NOT EXISTS keyword_url_matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            master_id INTEGER NOT NULL,
            stt INTEGER NOT NULL UNIQUE,
            primary_keyword TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            primary_matched_url TEXT,
            candidate_urls_json TEXT DEFAULT '[]',
            gsc_top_query TEXT,
            confidence REAL DEFAULT 0.0,
            match_layer TEXT,
            evidence_reason TEXT NOT NULL,
            cannibalization_risk INTEGER DEFAULT 0,
            human_approved INTEGER DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "opportunities": """
        CREATE TABLE IF NOT EXISTS opportunities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            website_id INTEGER DEFAULT 1,
            master_id INTEGER,
            stt INTEGER,
            target_keyword TEXT NOT NULL,
            target_url TEXT,
            recommended_action TEXT NOT NULL,
            priority_tier TEXT DEFAULT 'P0',
            cluster TEXT,
            position_bucket TEXT DEFAULT 'UNKNOWN',
            opportunity_score REAL DEFAULT 0.0,
            score_breakdown_json TEXT DEFAULT '{}',
            expected_impact TEXT DEFAULT 'Medium',
            confidence_level TEXT DEFAULT 'Medium',
            effort_estimate TEXT DEFAULT 'M (2-4 giờ)',
            data_source_label TEXT DEFAULT 'SNAPSHOT',
            explanation TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(target_keyword, target_url)
        );
    """,
    "seo_tasks": """
        CREATE TABLE IF NOT EXISTS seo_tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            opportunity_id INTEGER,
            master_id INTEGER,
            phase_week TEXT NOT NULL,
            day_number INTEGER DEFAULT 1,
            task_title TEXT NOT NULL,
            task_type TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            target_keyword TEXT,
            target_url TEXT,
            priority TEXT DEFAULT 'P0',
            opportunity_score REAL DEFAULT 0.0,
            expected_impact TEXT DEFAULT 'High',
            effort_level TEXT DEFAULT 'Medium',
            owner TEXT DEFAULT 'SEO Specialist',
            due_date TEXT,
            kanban_status TEXT DEFAULT 'Backlog',
            baseline_metrics_json TEXT DEFAULT '{}',
            after_metrics_json TEXT DEFAULT '{}',
            change_log TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "ai_briefs": """
        CREATE TABLE IF NOT EXISTS ai_briefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            master_id INTEGER,
            stt INTEGER,
            primary_keyword TEXT NOT NULL,
            wp_category TEXT NOT NULL,
            search_intent TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            target_url TEXT,
            target_persona TEXT,
            content_angle TEXT,
            outline_json TEXT NOT NULL,
            entities_json TEXT DEFAULT '[]',
            product_facts_used_json TEXT DEFAULT '[]',
            internal_links_plan_json TEXT DEFAULT '[]',
            missing_evidence_json TEXT DEFAULT '[]',
            word_count_target TEXT DEFAULT '1800-2500',
            status TEXT DEFAULT 'READY',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "article_drafts": """
        CREATE TABLE IF NOT EXISTS article_drafts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            brief_id INTEGER,
            master_id INTEGER,
            stt INTEGER,
            primary_keyword TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            target_existing_url TEXT,
            seo_title TEXT NOT NULL,
            meta_description TEXT NOT NULL,
            slug TEXT NOT NULL,
            excerpt TEXT,
            wp_category TEXT NOT NULL,
            search_intent TEXT NOT NULL,
            featured_image_brief TEXT,
            html_content TEXT NOT NULL,
            word_count INTEGER DEFAULT 0,
            wp_theme_renders_h1 INTEGER DEFAULT 0,
            internal_links_json TEXT DEFAULT '[]',
            facts_to_recheck_json TEXT DEFAULT '[]',
            image_requirements_json TEXT DEFAULT '[]',
            suggested_schema TEXT DEFAULT 'Article, FAQPage',
            qa_status TEXT DEFAULT 'PENDING',
            qa_report_json TEXT DEFAULT '{}',
            approval_status TEXT DEFAULT 'DRAFT_PENDING_REVIEW',
            approved_by TEXT,
            approved_at TEXT,
            wp_post_id INTEGER,
            mock_post_id INTEGER,
            staged_update_diff TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "article_versions": """
        CREATE TABLE IF NOT EXISTS article_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id INTEGER NOT NULL,
            version_number INTEGER NOT NULL,
            change_reason TEXT DEFAULT 'Initial generation',
            seo_title TEXT,
            meta_description TEXT,
            html_content TEXT NOT NULL,
            qa_status TEXT,
            created_by TEXT DEFAULT 'AI_Writer',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "internal_link_suggestions": """
        CREATE TABLE IF NOT EXISTS internal_link_suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_url TEXT NOT NULL,
            target_url TEXT NOT NULL,
            target_type TEXT DEFAULT 'post',
            cluster TEXT NOT NULL,
            suggested_anchor TEXT NOT NULL,
            relevance_reason TEXT NOT NULL,
            context_snippet TEXT,
            target_http_status INTEGER DEFAULT 200,
            status TEXT DEFAULT 'SUGGESTED',
            approved_by TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_url, target_url, suggested_anchor)
        );
    """,
    "wordpress_posts": """
        CREATE TABLE IF NOT EXISTS wordpress_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            wp_post_id INTEGER NOT NULL UNIQUE,
            is_mock INTEGER DEFAULT 0,
            post_type TEXT DEFAULT 'post',
            title TEXT NOT NULL,
            slug TEXT NOT NULL,
            url TEXT NOT NULL,
            status TEXT DEFAULT 'draft',
            categories_json TEXT DEFAULT '[]',
            excerpt TEXT,
            content_html TEXT,
            previous_content_backup TEXT,
            featured_media_id INTEGER,
            seo_meta_json TEXT DEFAULT '{}',
            last_synced_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "audit_logs": """
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            actor TEXT NOT NULL,
            action_type TEXT NOT NULL,
            entity_type TEXT NOT NULL,
            entity_id TEXT,
            details_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'SUCCESS',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    # --- Phase 3: Workflow Engine ---
    "workflow_jobs": """
        CREATE TABLE IF NOT EXISTS workflow_jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL UNIQUE,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            priority INTEGER DEFAULT 5,
            dependencies_json TEXT DEFAULT '[]',
            input_json TEXT DEFAULT '{}',
            result_json TEXT DEFAULT '{}',
            error TEXT DEFAULT '',
            attempts INTEGER DEFAULT 0,
            max_attempts INTEGER DEFAULT 3,
            started_at TEXT,
            finished_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "approval_queue": """
        CREATE TABLE IF NOT EXISTS approval_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id INTEGER NOT NULL,
            job_id TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'PENDING',
            requested_by TEXT DEFAULT 'system',
            decided_by TEXT DEFAULT '',
            decided_at TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (draft_id) REFERENCES article_drafts(id)
        );
    """,
    "token_usage_log": """
        CREATE TABLE IF NOT EXISTS token_usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT DEFAULT '',
            module TEXT NOT NULL,
            model_name TEXT NOT NULL,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            cost_usd REAL DEFAULT 0.0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    # --- Phase 6: Advanced 15-Layer QA Pipeline ---
    "competitor_audit_runs": """
        CREATE TABLE IF NOT EXISTS competitor_audit_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL, htd_url TEXT NOT NULL, competitor_url TEXT NOT NULL,
            status TEXT NOT NULL, checked_at TEXT NOT NULL, evidence_json TEXT NOT NULL
        );
    """,
    "autonomous_plan_runs": """
        CREATE TABLE IF NOT EXISTS autonomous_plan_runs (
            plan_key TEXT PRIMARY KEY, status TEXT NOT NULL, response_json TEXT NOT NULL DEFAULT '{}',
            error TEXT NOT NULL DEFAULT '', retry_after TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "autonomous_plan_items": """
        CREATE TABLE IF NOT EXISTS autonomous_plan_items (
            item_key TEXT PRIMARY KEY, plan_key TEXT NOT NULL, stt INTEGER NOT NULL,
            target_url TEXT NOT NULL, action TEXT NOT NULL, task_id INTEGER NOT NULL,
            input_hash TEXT NOT NULL, due_date TEXT NOT NULL, reason TEXT NOT NULL,
            instructions TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "human_wp_deliveries": """
        CREATE TABLE IF NOT EXISTS human_wp_deliveries (
            delivery_key TEXT PRIMARY KEY, draft_id INTEGER NOT NULL, status TEXT NOT NULL,
            remote_id INTEGER, delivery_type TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "serp_search_cache": """
        CREATE TABLE IF NOT EXISTS serp_search_cache (
            cache_key TEXT PRIMARY KEY, response_json TEXT NOT NULL,
            checked_at TEXT NOT NULL, expires_at TEXT NOT NULL
        );
    """,
    "content_optimization_runs": """
        CREATE TABLE IF NOT EXISTS content_optimization_runs (
            run_key TEXT PRIMARY KEY, stt INTEGER NOT NULL, target_url TEXT NOT NULL,
            input_hash TEXT NOT NULL, job_id TEXT NOT NULL, task_id INTEGER NOT NULL,
            status TEXT NOT NULL, draft_id INTEGER, checkpoint_json TEXT NOT NULL DEFAULT '{}',
            tokens_reserved INTEGER NOT NULL DEFAULT 0, reserved_cost_usd REAL NOT NULL DEFAULT 0,
            actual_cost_usd REAL, error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
    """,
    "automation_runtime": """
        CREATE TABLE IF NOT EXISTS automation_runtime (
            id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL,
            scheduler_enabled INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
        );
    """,
    "automation_leases": """
        CREATE TABLE IF NOT EXISTS automation_leases (
            resource TEXT PRIMARY KEY, owner TEXT NOT NULL, expires_at TEXT NOT NULL, heartbeat_at TEXT NOT NULL
        );
    """,
    "automation_schedules": """
        CREATE TABLE IF NOT EXISTS automation_schedules (
            name TEXT PRIMARY KEY, job_type TEXT NOT NULL, interval_hours INTEGER NOT NULL,
            priority INTEGER NOT NULL, enabled INTEGER NOT NULL, description TEXT NOT NULL
        );
    """,
    "sync_watermarks": """
        CREATE TABLE IF NOT EXISTS sync_watermarks (
            source TEXT NOT NULL, scope TEXT NOT NULL, data_label TEXT NOT NULL,
            range_start TEXT NOT NULL, through_date TEXT NOT NULL, last_success_at TEXT NOT NULL,
            PRIMARY KEY(source,scope,data_label)
        );
    """,
    "sync_day_coverage": """
        CREATE TABLE IF NOT EXISTS sync_day_coverage (
            source TEXT NOT NULL, scope TEXT NOT NULL, data_label TEXT NOT NULL,
            metric_date TEXT NOT NULL, completed_at TEXT NOT NULL,
            PRIMARY KEY(source,scope,data_label,metric_date)
        );
    """,
    "source_daily_metrics": """
        CREATE TABLE IF NOT EXISTS source_daily_metrics (
            source TEXT NOT NULL, scope TEXT NOT NULL, data_label TEXT NOT NULL,
            metric_date TEXT NOT NULL, entity_key TEXT NOT NULL, row_json TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            PRIMARY KEY(source,scope,data_label,metric_date,entity_key)
        );
    """,
    "independent_reviews": """
        CREATE TABLE IF NOT EXISTS independent_reviews (
            review_key TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL,
            evidence_hash TEXT NOT NULL,
            ruleset_version TEXT NOT NULL,
            model_name TEXT NOT NULL,
            status TEXT NOT NULL,
            response_json TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    """,
    "qa_evaluations": """
        CREATE TABLE IF NOT EXISTS qa_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            draft_id INTEGER,
            target_url TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            ruleset_version TEXT DEFAULT 'v5.15layers',
            overall_status TEXT NOT NULL,
            composite_score INTEGER NOT NULL,
            blocker_count INTEGER DEFAULT 0,
            high_count INTEGER DEFAULT 0,
            medium_count INTEGER DEFAULT 0,
            low_count INTEGER DEFAULT 0,
            passed_layers_count INTEGER DEFAULT 0,
            total_layers INTEGER DEFAULT 15,
            token_cost_usd REAL DEFAULT 0.0,
            tokens_used INTEGER DEFAULT 0,
            execution_time_ms REAL DEFAULT 0.0,
            evaluated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """,
    "qa_layer_results": """
        CREATE TABLE IF NOT EXISTS qa_layer_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            layer_num INTEGER NOT NULL,
            layer_id TEXT NOT NULL,
            layer_name TEXT NOT NULL,
            layer_type TEXT NOT NULL,
            status TEXT NOT NULL,
            score INTEGER NOT NULL,
            checks_passed INTEGER DEFAULT 0,
            total_checks INTEGER DEFAULT 0,
            execution_time_ms REAL DEFAULT 0.0,
            details_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (evaluation_id) REFERENCES qa_evaluations(id)
        );
    """,
    "qa_issues": """
        CREATE TABLE IF NOT EXISTS qa_issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evaluation_id INTEGER NOT NULL,
            layer_id TEXT NOT NULL,
            error_code TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            evidence TEXT DEFAULT '',
            remediation TEXT DEFAULT '',
            location TEXT DEFAULT '',
            status TEXT DEFAULT 'OPEN',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (evaluation_id) REFERENCES qa_evaluations(id)
        );
    """
}
