// Generated from the local Faultbook OpenAPI schema. Do not edit.

export interface paths {
    "/api/batches": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Available Batches */
        get: operations["available_batches_api_batches_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/blind-tests": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Update Blind Test */
        post: operations["update_blind_test_api_blind_tests_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/blind-tests/plan": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Sample Size */
        post: operations["sample_size_api_blind_tests_plan_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/budget": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Update Budget */
        post: operations["update_budget_api_budget_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/compare": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Compare Runs */
        post: operations["compare_runs_api_compare_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/compare/evidence": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Inspect Runs */
        post: operations["inspect_runs_api_compare_evidence_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/external-verdicts": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Imported Verdicts */
        post: operations["imported_verdicts_api_external_verdicts_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/images": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Images */
        get: operations["list_images_api_images_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/images/{batch}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Load Images */
        get: operations["load_images_api_images__batch__get"];
        put?: never;
        /** Label Image */
        post: operations["label_image_api_images__batch__post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/images/{batch}/{item}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Original Image */
        get: operations["original_image_api_images__batch___item__file_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/images/detection": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Detection */
        post: operations["import_detection_api_images_detection_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/images/generated": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Import Generated */
        post: operations["import_generated_api_images_generated_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/imports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start */
        post: operations["start_api_imports_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/imports/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Status */
        get: operations["status_api_imports__key__get"];
        put?: never;
        post?: never;
        /** Cancel */
        delete: operations["cancel_api_imports__key__delete"];
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/imports/{key}/confirm": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Confirm */
        post: operations["confirm_api_imports__key__confirm_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/imports/{key}/file": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /** Upload */
        put: operations["upload_api_imports__key__file_put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/imports/{key}/mapping": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Map File */
        post: operations["map_file_api_imports__key__mapping_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Items */
        get: operations["items_api_items_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items/{key}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Item */
        get: operations["item_api_items__key__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items/{key}/history": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Item History */
        get: operations["item_history_api_items__key__history_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items/{key}/history/{entry}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Item History Entry */
        get: operations["item_history_entry_api_items__key__history__entry__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items/{key}/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Item Review */
        get: operations["item_review_api_items__key__review_get"];
        put?: never;
        /** Save Evidence Review */
        post: operations["save_evidence_review_api_items__key__review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/items/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Search */
        post: operations["search_api_items_search_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/judges": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Update Judge */
        post: operations["update_judge_api_judges_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/regressions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Regression Cases */
        post: operations["regression_cases_api_regressions_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/review": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Update Review */
        post: operations["update_review_api_review_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        Amount: number;
        /** AskModel */
        AskModel: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "model";
            model: components["schemas"]["ModelName"];
            target?: components["schemas"]["ModelTarget"] | null;
        };
        /** Assessment */
        Assessment: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "meets" | "exceeds" | "inconclusive";
            interval: components["schemas"]["Interval"] | null;
            rate: components["schemas"]["Proportion"];
        };
        /** Attempt */
        Attempt: {
            /** Execution */
            execution: string | null;
            /** Key */
            key: string;
            /** Review */
            review: ("Pass" | "Fail" | "Defer") | null;
            /**
             * Selected
             * @default false
             */
            selected: boolean;
            state: components["schemas"]["OutcomeState"];
        };
        /** BlindInput */
        BlindInput: {
            evidence: components["schemas"]["DevelopmentItem"] | null;
            /** Position */
            position: number;
            /** Test */
            test: number;
        };
        /** BlindPlan */
        BlindPlan: {
            /** False Alarm Limit */
            false_alarm_limit: number;
            /** Miss Limit */
            miss_limit: number;
            /** Population */
            population: string;
            /** Sampling */
            sampling: string;
            /**
             * Selection
             * @enum {string}
             */
            selection: "batch" | "random";
        };
        /** BlindReport */
        BlindReport: {
            /** Alarm Guidance */
            alarm_guidance: string;
            calibration: components["schemas"]["Calibration"];
            /** Comparators */
            comparators: components["schemas"]["Comparator"][];
            counts: components["schemas"]["Counts"];
            false_alarms: components["schemas"]["Assessment"];
            flagged: components["schemas"]["Proportion"];
            human: components["schemas"]["HumanEstimate"] | null;
            /** Limitation */
            limitation: string | null;
            /** Miss Guidance */
            miss_guidance: string;
            misses: components["schemas"]["Assessment"];
        };
        /** BlindTest */
        BlindTest: {
            comparison?: components["schemas"]["FrozenJudge"] | null;
            /**
             * Comparison Read
             * @default 0
             */
            comparison_read: number;
            comparison_report?: components["schemas"]["BlindReport"] | null;
            /**
             * Comparison Spent
             * @default 0
             */
            comparison_spent: number;
            /** Completed */
            completed: number;
            /** Id */
            id: number;
            judge: components["schemas"]["FrozenJudge"];
            left_out: components["schemas"]["LeftOut"];
            plan: components["schemas"]["BlindPlan"];
            /** Problem */
            problem: string | null;
            /** Read */
            read: number;
            report: components["schemas"]["BlindReport"] | null;
            shared?: components["schemas"]["SharedReport"] | null;
            /**
             * Spent
             * @default 0
             */
            spent: number;
            /** Stale */
            stale: boolean;
            /**
             * Status
             * @enum {string}
             */
            status: "reading" | "interrupted" | "ready";
            /** Total */
            total: number;
        };
        /** BlindTests */
        BlindTests: {
            /** Alternatives */
            alternatives?: components["schemas"]["FrozenJudge"][];
            comparison_quote?: components["schemas"]["Quote"] | null;
            input: components["schemas"]["BlindInput"] | null;
            judge: components["schemas"]["FrozenJudge"] | null;
            locked: components["schemas"]["LockedInputs"] | null;
            quote: components["schemas"]["Quote"] | null;
            /** Tests */
            tests: components["schemas"]["BlindTest"][];
        };
        /** Body_import_detection_api_images_detection_post */
        Body_import_detection_api_images_detection_post: {
            /** Category */
            category: number;
            /** Completion */
            completion?: string | null;
            /** Confidence */
            confidence: number;
            /** Frozen From */
            frozen_from?: string | null;
            /** Images */
            images: string[];
            /**
             * Predictions
             * Format: binary
             */
            predictions: string;
            /**
             * References
             * Format: binary
             */
            references: string;
            /** Run */
            run: string;
            /** Source */
            source: string;
        };
        /** Body_import_generated_api_images_generated_post */
        Body_import_generated_api_images_generated_post: {
            /** Group */
            group: string;
            /** Images */
            images: string[];
            /** Prompt */
            prompt: string;
            /** Run */
            run: string;
            /** Source */
            source: string;
            /**
             * Split
             * @default development
             * @enum {string}
             */
            split: "development" | "test";
        };
        /** Box */
        Box: {
            /** Bbox */
            bbox: [
                number,
                number,
                number,
                number
            ];
            /** Category Id */
            category_id: number;
            /**
             * Crowd
             * @default false
             */
            crowd: boolean;
            /**
             * Disputed
             * @default false
             */
            disputed: boolean;
            /** Id */
            id: number;
            /** Name */
            name: string | null;
            /** Score */
            score?: number | null;
        };
        /** BoxAssessment */
        BoxAssessment: {
            /** Extra */
            extra?: number[];
            /** Matches */
            matches?: components["schemas"]["BoxMatch"][];
            /** Missed */
            missed?: number[];
            /** Reason */
            reason: string;
            /**
             * Status
             * @enum {string}
             */
            status: "pass" | "fail" | "missing" | "unsupported" | "no_reference";
        };
        /** BoxMatch */
        BoxMatch: {
            /** Iou */
            iou: number;
            /** Prediction */
            prediction: number;
            /** Reference */
            reference: number;
        };
        /**
         * BudgetState
         * @description Amounts in millionths of a dollar for one calendar month in UTC.
         */
        BudgetState: {
            /** Elsewhere */
            elsewhere: number | null;
            /** Has Key */
            has_key: boolean;
            /** Held */
            held: number;
            /** Limit */
            limit: number | null;
            /** Month */
            month: string;
            /** Remaining */
            remaining: number | null;
            /** Spent */
            spent: number;
        };
        /** Calibration */
        Calibration: {
            sensitivity: components["schemas"]["Proportion"];
            specificity: components["schemas"]["Proportion"];
        };
        /** Candidate */
        Candidate: {
            /** Frozen */
            frozen: boolean;
            /** Id */
            id: number;
            /** Reason */
            reason: string;
            snapshot: components["schemas"]["Snapshot"];
            /** Stale */
            stale: boolean;
        };
        /** @enum {string} */
        Change: "regressed" | "recovered" | "both_completed" | "both_failed" | "incomplete" | "unpaired" | "unresolved" | "same_run";
        /** Comparator */
        Comparator: {
            false_alarms: components["schemas"]["Proportion"];
            misses: components["schemas"]["Proportion"];
            /**
             * Name
             * @enum {string}
             */
            name: "Always flag" | "Always clear";
        };
        /** Compare */
        Compare: {
            /** After */
            after: string;
            /** Before */
            before: string;
            /** Choices */
            choices?: components["schemas"]["Pick"][];
            filter?: components["schemas"]["Change"] | null;
            /**
             * Page
             * @default 1
             */
            page: number;
        };
        /** Comparison */
        Comparison: {
            /** After Completed */
            after_completed: number;
            /** Before Completed */
            before_completed: number;
            /** Comparable */
            comparable: number;
            /** Counts */
            counts: {
                [key: string]: number;
            };
            /** More */
            more: boolean;
            /** Rows */
            rows: components["schemas"]["Pair"][];
            /** Total */
            total: number;
        };
        /** @enum {string} */
        Completion: "completed" | "skipped" | "failed" | "unknown";
        /** @constant */
        ConfirmedResponse: true;
        /** Contains */
        Contains: {
            /** Case Sensitive */
            case_sensitive: boolean;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "contains";
            /** Text */
            text: string;
        };
        /** Counts */
        Counts: {
            /** Deferred */
            deferred: number;
            /** Empty */
            empty: number;
            /** Errors */
            errors: number;
            /** Invalid */
            invalid: number;
            /** Malformed */
            malformed: number;
            /** Missing */
            missing: number;
            /** Omitted Failures */
            omitted_failures: number;
            /** Omitted Passes */
            omitted_passes: number;
            /** Requested */
            requested: number;
            /** Unreviewed */
            unreviewed: number;
            /** Valid */
            valid: number;
        };
        /** CreatePair */
        CreatePair: {
            /** Contrast */
            contrast: number;
            /** Failure */
            failure: number;
            /**
             * Kind
             * @constant
             */
            kind: "create";
            rule: components["schemas"]["RegressionRule"];
        };
        /** Criteria */
        Criteria: {
            /** Definition */
            definition: string;
            /** Failed */
            failed: string;
            /** Mode */
            mode: number;
            /** Passed */
            passed: string;
            /** Rubric */
            rubric: number;
            /** Rule */
            rule: string;
        };
        /** Decide */
        Decide: {
            /** Call */
            call: string | null;
            /** Execution */
            execution: string;
            /**
             * Kind
             * @constant
             */
            kind: "decide";
            /** Mode */
            mode: number;
            /** Note */
            note: string;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Revision */
            revision: number;
            /** Rubric */
            rubric: number;
            /**
             * Value
             * @enum {string}
             */
            value: "Pass" | "Fail" | "Defer" | "Present" | "Absent" | "Unreviewed";
            /** Version */
            version: number;
        };
        /** @enum {string} */
        Decision: "Pass" | "Fail" | "Defer";
        /** Define */
        Define: {
            fields: components["schemas"]["Rubric"];
            /**
             * Kind
             * @constant
             */
            kind: "define";
            /** Mode */
            mode: number;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Version */
            version: number;
        };
        /** Detection */
        Detection: {
            completion: components["schemas"]["Completion"];
            /** Image Id */
            image_id: number;
            /** Predictions */
            predictions: components["schemas"]["Box"][];
            /** References */
            references: components["schemas"]["Box"][];
        };
        /** DetectionReport */
        DetectionReport: {
            /** Deferred */
            deferred: number;
            /** Extra Boxes */
            extra_boxes: number;
            false_alarms: components["schemas"]["Proportion"];
            missed_images: components["schemas"]["Proportion"];
            misses: components["schemas"]["Proportion"];
            /** Missing */
            missing: number;
            /** No Reference */
            no_reference: number;
            /** Unsupported */
            unsupported: number;
        };
        /** DetectionRule */
        DetectionRule: {
            /** Category */
            category: number;
            /** Confidence */
            confidence: number;
            /** Min Iou */
            min_iou: number;
            /** Name */
            name: string;
            /** Version */
            version: string;
        };
        /** DevelopmentItem */
        DevelopmentItem: {
            /** Conflicting */
            conflicting: boolean | null;
            /** Evidence */
            evidence?: components["schemas"]["EvidenceFact"][];
            /** Execution Id */
            execution_id: string | null;
            /** Execution Id Kind */
            execution_id_kind: ("integer" | "string") | null;
            /** Id */
            id: string;
            /** Input */
            input: string | null;
            input_kind: components["schemas"]["ValueKind"] | null;
            outcome: components["schemas"]["Outcome"];
            /** Reference */
            reference: string | null;
            reference_kind: components["schemas"]["ValueKind"] | null;
            review?: components["schemas"]["ReviewSummary"] | null;
            /** Source */
            source: string;
            trace: components["schemas"]["TraceEvidence"] | null;
            /** Trace Unavailable */
            trace_unavailable: boolean;
            /** Unresolved */
            unresolved: boolean;
        };
        /** Difference */
        Difference: {
            /** After */
            after?: string | null;
            after_call?: components["schemas"]["TraceSpan"] | null;
            /** Before */
            before?: string | null;
            before_call?: components["schemas"]["TraceSpan"] | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "tool" | "evidence" | "unavailable" | "unchanged";
            /** Position */
            position?: number | null;
            /**
             * Shortened
             * @default false
             */
            shortened: boolean;
        };
        /** DuplicateRow */
        DuplicateRow: {
            /** First Line */
            first_line: number;
            /** Repeated Line */
            repeated_line: number;
        };
        Evidence: {
            [key: string]: string | number | components["schemas"]["ToolErrorRange"] | components["schemas"]["ToolResult"][];
        };
        /** EvidenceChoice */
        EvidenceChoice: {
            /** Id */
            id: string;
            /** Item */
            item: string;
            /** Sources */
            sources: components["schemas"]["EvidenceSource"][];
            value: components["schemas"]["EvidenceValue"];
        };
        /** EvidenceDecision */
        EvidenceDecision: {
            action: components["schemas"]["ReviewAction"];
            /** Choice */
            choice: string;
            reason: components["schemas"]["Reason"];
            /** Snapshot */
            snapshot: string;
        };
        /** EvidenceFact */
        EvidenceFact: {
            /** Label */
            label: string;
            /** Step Id */
            step_id?: string | null;
            value: components["schemas"]["EvidenceValue"];
        };
        /** @enum {string} */
        EvidenceField: "input" | "answer" | "tool_errors" | "tool_results";
        /** EvidenceHistory */
        EvidenceHistory: {
            /** Entries */
            entries: components["schemas"]["EvidenceSource"][];
            /** Truncated */
            truncated: boolean;
        };
        /** EvidenceReview */
        EvidenceReview: {
            /** Conflicts */
            conflicts: components["schemas"]["FieldConflict"][];
            /** Decisions */
            decisions: components["schemas"]["ReviewDecision"][];
            input: components["schemas"]["InputAmbiguity"] | null;
            /** Matches */
            matches: components["schemas"]["MatchCandidate"][];
            run: components["schemas"]["ReviewRun"];
            /** Snapshot */
            snapshot: string | null;
            /** Truncated */
            truncated: boolean;
        };
        /** EvidenceSource */
        EvidenceSource: {
            /** Adapter */
            adapter: string;
            /** Filename */
            filename: string | null;
            /** Id */
            id: string;
            /** Origin */
            origin: string | null;
            selection?: components["schemas"]["SelectionProvenance"] | null;
            /** Source */
            source: string;
            /** Versions */
            versions: {
                [key: string]: string;
            };
        };
        /** EvidenceValue */
        EvidenceValue: {
            kind: components["schemas"]["ValueKind"];
            /** Text */
            text: string;
            /** Truncated */
            truncated: boolean;
        };
        /** Example */
        Example: {
            /** Execution */
            execution: string;
            /** Input Id */
            input_id: string;
            /** Key */
            key: string;
            /** Label */
            label: number;
            /**
             * Outcome
             * @enum {string}
             */
            outcome: "Pass" | "Fail";
            /** Source */
            source: string;
        };
        /** ExportPair */
        ExportPair: {
            /**
             * Kind
             * @constant
             */
            kind: "export";
            /** Pair */
            pair: string;
            /** Revision */
            revision: number;
        };
        /** ExternalResult */
        ExternalResult: {
            /** Error */
            error: string | null;
            /** Execution */
            execution: string;
            /**
             * Human
             * @enum {string}
             */
            human: "Pass" | "Fail";
            /** Key */
            key: string;
            /** Stale */
            stale: boolean;
            /**
             * Verdict
             * @enum {string}
             */
            verdict: "Pass" | "Fail" | "Ungraded" | "Error";
            /** Version */
            version: string | null;
        };
        /** ExternalVerdicts */
        ExternalVerdicts: {
            /** Batches */
            batches: components["schemas"]["VerdictBatch"][];
            report?: components["schemas"]["VerdictReport"] | null;
        };
        /** FieldConflict */
        FieldConflict: {
            /** Label */
            label: string;
            /** Options */
            options: components["schemas"]["EvidenceChoice"][];
            /** Step Id */
            step_id?: string | null;
        };
        /** FrozenJudge */
        FrozenJudge: {
            /** Id */
            id: number;
            snapshot: components["schemas"]["Snapshot"];
        };
        /** Group */
        Group: {
            /**
             * Kind
             * @constant
             */
            kind: "group";
            /** Mode */
            mode: number;
            /** Notes */
            notes: number[];
            /**
             * Operation
             * @enum {string}
             */
            operation: "add" | "move" | "remove";
            /** Version */
            version: number;
        };
        /** HistoricalEvidence */
        HistoricalEvidence: {
            entry: components["schemas"]["EvidenceSource"];
            execution_id?: components["schemas"]["EvidenceValue"] | null;
            /** Facts */
            facts: components["schemas"]["EvidenceFact"][];
            input_id?: components["schemas"]["EvidenceValue"] | null;
            /** Truncated */
            truncated: boolean;
        };
        /** HumanEstimate */
        HumanEstimate: {
            interval: components["schemas"]["Interval"] | null;
            rate: components["schemas"]["Proportion"];
        };
        /** ImageBatch */
        ImageBatch: {
            /** Compared */
            compared: number | null;
            /** Count */
            count: number;
            /** Id */
            id: string;
            rule: components["schemas"]["DetectionRule"] | null;
            /** Run */
            run: string;
            /** Source */
            source: string;
            split: components["schemas"]["Role"];
        };
        /** ImageItem */
        ImageItem: {
            assessment?: components["schemas"]["BoxAssessment"] | null;
            /**
             * Available
             * @default true
             */
            available: boolean;
            /** Blocked */
            blocked?: string | null;
            detection?: components["schemas"]["Detection"] | null;
            /** Height */
            height: number;
            /** Id */
            id: string;
            /** Name */
            name: string;
            /** Width */
            width: number;
        };
        /** ImageReview */
        ImageReview: {
            batch: components["schemas"]["ImageBatch"];
            /** Group */
            group: string | null;
            /** History */
            history: components["schemas"]["Label"][];
            /** Items */
            items: components["schemas"]["ImageItem"][];
            /** Prompt */
            prompt: string | null;
            /** Ready */
            ready: boolean;
            report: components["schemas"]["DetectionReport"] | null;
            /** Version */
            version: number;
        };
        /** @enum {string} */
        ImportFormat: "jsonl" | "otlp";
        /** InputAmbiguity */
        InputAmbiguity: {
            /** Options */
            options: components["schemas"]["EvidenceChoice"][];
            /** Runs */
            runs: components["schemas"]["ReviewRun"][];
        };
        /** Inspect */
        Inspect: {
            /**
             * Kind
             * @constant
             */
            kind: "inspect";
            /** Mode */
            mode: number;
            /** Rubric */
            rubric: number;
        };
        /** InspectPair */
        InspectPair: {
            /** After */
            after: string;
            /** Before */
            before: string;
            /** Left */
            left: string;
            /** Right */
            right: string;
        };
        /** Interval */
        Interval: {
            /** High */
            high: number;
            /** Low */
            low: number;
        };
        ItemFilter: ("all" | "conflict" | "review") | components["schemas"]["OutcomeState"];
        /** ItemKey */
        ItemKey: {
            /** Id */
            id: string;
        };
        /** ItemPage */
        ItemPage: {
            /** Items */
            items: components["schemas"]["ItemSummary"][];
            /** More */
            more: boolean;
        };
        /** Items */
        Items: {
            /** Items */
            items: components["schemas"]["ItemKey"][];
        };
        /** ItemSearch */
        ItemSearch: {
            /** @default all */
            filter: components["schemas"]["ItemFilter"];
            /**
             * Page
             * @default 0
             */
            page: number;
            /**
             * Search
             * @default
             */
            search: string;
        };
        /** ItemSummary */
        ItemSummary: {
            /** Conflicting */
            conflicting: boolean;
            /** Execution Id */
            execution_id: string | null;
            /** Id */
            id: string;
            /** Input */
            input: string | null;
            /** Needs Review */
            needs_review: boolean;
            outcome: components["schemas"]["OutcomeState"];
            /** Source */
            source: string;
        };
        /** @enum {string} */
        JobStatus: "awaiting_file" | "receiving" | "needs_mapping" | "validating_mapping" | "ready" | "committing" | "interrupted" | "expired" | "rejected" | "complete" | "unconfirmed";
        Json: boolean | number | string | components["schemas"]["Json"][] | {
            [key: string]: components["schemas"]["Json"];
        } | null;
        JsonValue: unknown;
        /** JudgeState */
        JudgeState: {
            /** Batch */
            batch: string;
            /** Candidates */
            candidates: components["schemas"]["Candidate"][];
            /** Eligible */
            eligible: string[];
            /** Instructions */
            instructions: string | null;
            /** Items */
            items: components["schemas"]["ReviewItem"][];
            /** Missing */
            missing: string | null;
            /** Models */
            models: components["schemas"]["ModelOption"][];
            preview: components["schemas"]["Payload"] | null;
            quote: components["schemas"]["Quote"] | null;
            /** Request */
            request: string | null;
            /** Runs */
            runs: components["schemas"]["Run"][];
            /** Sources */
            sources: components["schemas"]["SourceField"][];
        };
        /** Label */
        Label: {
            /** Call */
            call: string | null;
            /** Execution */
            execution: string;
            /** Id */
            id: number;
            /**
             * Informed
             * @default false
             */
            informed: boolean;
            /**
             * Kind
             * @constant
             */
            kind: "decide";
            /** Mode */
            mode: number;
            /** Note */
            note: string;
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Reversed */
            reversed: boolean;
            /** Reviewer */
            reviewer: string;
            /** Revision */
            revision: number;
            /** Rubric */
            rubric: number;
            /** Selection */
            selection: string;
            /**
             * Value
             * @enum {string}
             */
            value: "Pass" | "Fail" | "Defer" | "Present" | "Absent" | "Unreviewed";
            /** Version */
            version: number;
        };
        /** LabelInput */
        LabelInput: {
            /**
             * Decision
             * @enum {string}
             */
            decision: "Present" | "Absent" | "Defer";
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "label";
            /** Mode */
            mode: number;
            /** Position */
            position: number;
            /** Test */
            test: number;
        };
        /**
         * LeftOut
         * @description Count reserved inputs a test cannot use: seen before, held by another test, or unusable.
         */
        LeftOut: {
            /** Held */
            held: number;
            /** Seen */
            seen: number;
            /** Unusable */
            unusable: number;
        };
        /** Length */
        Length: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "length";
            /** Maximum */
            maximum: number;
        };
        /** ListPairs */
        ListPairs: {
            /**
             * Kind
             * @constant
             */
            kind: "list";
        };
        /** ListTests */
        ListTests: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "list";
            /** Mode */
            mode: number;
        };
        /** ListVerdicts */
        ListVerdicts: {
            /**
             * Kind
             * @constant
             */
            kind: "list";
        };
        /** LockedInputs */
        LockedInputs: {
            /** Available */
            available: number;
            /** Digest */
            digest: string;
            /** Hand Picked */
            hand_picked: boolean;
            left_out: components["schemas"]["LeftOut"];
            /** Sources */
            sources: components["schemas"]["SourceField"][];
        };
        /** MapImport */
        MapImport: {
            mapping: components["schemas"]["MappingChoices"];
            /** Template */
            template: {
                [key: string]: components["schemas"]["JsonValue"];
            };
        };
        /** MappingChoices */
        MappingChoices: {
            /** Error */
            error?: string | null;
            /** Evidence */
            evidence?: string | null;
            /** Execution Id */
            execution_id?: string | null;
            /** External Error */
            external_error?: string | null;
            /** External Verdict */
            external_verdict?: string | null;
            /** External Version */
            external_version?: string | null;
            /** Input */
            input: string;
            /** Input Id */
            input_id?: string | null;
            /** Metadata */
            metadata?: string[];
            /** Missing */
            missing?: string | null;
            /** Reference */
            reference?: string | null;
            /** Response */
            response: string;
            response_confirmed: components["schemas"]["ConfirmedResponse"];
        };
        /** MappingIssue */
        MappingIssue: {
            /** Kind */
            kind: string;
            /** Line */
            line: number;
            /** Path */
            path: string;
        };
        /** @enum {string} */
        MappingReuseReason: "mapping_too_large" | "template_shape_incomplete" | "mapping_not_displayable";
        /** MatchCandidate */
        MatchCandidate: {
            /** Id */
            id: string;
            other: components["schemas"]["ReviewRun"];
        };
        /** Measurements */
        Measurements: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "measurement";
        };
        /** Mode */
        Mode: {
            /** Definition */
            definition: string;
            /** Failed */
            failed: string;
            /**
             * Fix
             * @enum {string}
             */
            fix: "None" | "Prompt" | "Tool";
            /** Id */
            id: number;
            /** Name */
            name: string;
            /** Passed */
            passed: string;
            /** Predecessors */
            predecessors: number[];
            /**
             * Reason
             * @default
             */
            reason: string;
            /** Revision */
            revision: number;
            /** Rule */
            rule: string;
        };
        ModelName: string;
        /** ModelOption */
        ModelOption: {
            /** Cost Basis */
            cost_basis: string;
            /** Destination */
            destination: string;
            /** Label */
            label: string;
            /** Missing Key */
            missing_key: string | null;
            /** Notice */
            notice: string;
            rule: components["schemas"]["AskModel"];
        };
        /** ModelTarget */
        ModelTarget: {
            /** Destination */
            destination: string;
            /** Name */
            name: string;
            /** Protocol */
            protocol: string;
        };
        /** Numbers */
        Numbers: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "numbers";
        };
        /** Open */
        Open: {
            /**
             * Kind
             * @constant
             */
            kind: "open";
        };
        /** OpenInput */
        OpenInput: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "open";
            /** Mode */
            mode: number;
            /** Position */
            position: number;
            /** Test */
            test: number;
        };
        /** @enum {string} */
        Operation: "model" | "tool" | "wrapper" | "span" | "log";
        /** Outcome */
        Outcome: {
            kind?: components["schemas"]["ValueKind"] | null;
            state: components["schemas"]["OutcomeState"];
            /** Text */
            text?: string | null;
        };
        /** @enum {string} */
        OutcomeState: "response" | "error" | "missing" | "unresolved";
        /** Overlap */
        Overlap: {
            /** Both */
            both: number;
            /** First Only */
            first_only: number;
            /** Neither */
            neither: number;
            /** Second Only */
            second_only: number;
            /** Total */
            total: number;
        };
        /** Pair */
        Pair: {
            /** After */
            after: components["schemas"]["Attempt"][];
            /** Before */
            before: components["schemas"]["Attempt"][];
            change: components["schemas"]["Change"];
            /** Input Id */
            input_id: string | null;
        };
        /** PairExport */
        PairExport: {
            /** Id */
            id: string;
            /** Preserve */
            preserve: string;
            /** Repair */
            repair: string;
            /** Revision */
            revision: number;
            /** Rule */
            rule: string;
            /**
             * Selection
             * @constant
             */
            selection: "challenge";
        };
        /** PairPreview */
        PairPreview: {
            /** Batch */
            batch: string;
            /** Contrast */
            contrast: components["schemas"]["Attempt"][];
            /** Failure */
            failure: components["schemas"]["Attempt"][];
            /** Pair */
            pair: string;
            /** Revision */
            revision: number;
            /** Token */
            token: string;
        };
        /** Payload */
        Payload: {
            evidence: components["schemas"]["Evidence"];
            /** Retry */
            retry?: string | null;
            /** Rule */
            rule: components["schemas"]["Contains"] | components["schemas"]["Length"] | components["schemas"]["ToolErrors"] | components["schemas"]["Numbers"] | components["schemas"]["Measurements"] | components["schemas"]["Reply"] | components["schemas"]["AskModel"];
        };
        /** Pick */
        Pick: {
            /** Key */
            key: string;
            /**
             * Side
             * @enum {string}
             */
            side: "before" | "after";
        };
        /** PlanningLimits */
        PlanningLimits: {
            /** Available */
            available: number;
            /** False Alarm Limit */
            false_alarm_limit: number;
            /** Miss Limit */
            miss_limit: number;
        };
        /** Prediction */
        Prediction: {
            /** Done */
            done: boolean;
            /** Execution */
            execution: string;
            /** Remaining */
            remaining: number;
            result: components["schemas"]["Result"] | null;
            /** Revision */
            revision: number;
            /** Stale */
            stale: boolean;
        };
        /** PreviewJudge */
        PreviewJudge: {
            /** Approvals */
            approvals?: string[];
            /** Execution */
            execution: string;
            /**
             * Kind
             * @constant
             */
            kind: "preview";
            /** Mode */
            mode: number;
            /** Revision */
            revision: number;
            /** Rubric */
            rubric: number;
            settings: components["schemas"]["Settings"];
        };
        /** PreviewPair */
        PreviewPair: {
            /** Batch */
            batch: string;
            /**
             * Kind
             * @constant
             */
            kind: "preview";
            /** Pair */
            pair: string;
            /** Revision */
            revision: number;
        };
        /** ProblemResponse */
        ProblemResponse: {
            /** Detail */
            detail: string;
        };
        ProcedureText: string;
        /** ProducerVersions */
        ProducerVersions: {
            code?: components["schemas"]["SourceText"] | null;
            dataset?: components["schemas"]["SourceText"] | null;
            model?: components["schemas"]["SourceText"] | null;
            producer?: components["schemas"]["SourceText"] | null;
            prompt?: components["schemas"]["SourceText"] | null;
            tools?: components["schemas"]["SourceText"] | null;
        };
        /** Proportion */
        Proportion: {
            /** Count */
            count: number;
            /** Total */
            total: number;
        };
        ProvenanceText: string;
        /** Quote */
        Quote: {
            /** Cost Basis */
            cost_basis: string;
            /** Destination */
            destination: string;
            /** Fields */
            fields: components["schemas"]["EvidenceField"][];
            /** Likely */
            likely: number;
            /** Maximum */
            maximum: number;
            /** Missing Key */
            missing_key: string | null;
            model: components["schemas"]["ModelName"];
            /** Notice */
            notice: string;
            /** Requests */
            requests: number;
            /** Skipped */
            skipped: number;
            /** Token */
            token: string;
        };
        /**
         * QuoteTest
         * @description Price a new test on the inputs shown, or the unread inputs of a stopped one.
         */
        QuoteTest: {
            /** Candidate */
            candidate?: number | null;
            /** Compare */
            compare?: number | null;
            /** Digest */
            digest?: string | null;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "quote";
            /** Mode */
            mode: number;
            /** Test */
            test?: number | null;
        };
        /** ReadBudget */
        ReadBudget: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "read";
        };
        Reason: string;
        /** Receipt */
        Receipt: {
            /** Errors */
            errors?: {
                [key: string]: number;
            };
            format?: components["schemas"]["ImportFormat"] | null;
            /** Id */
            id: string;
            /**
             * Issues
             * @default []
             */
            issues: components["schemas"]["MappingIssue"][];
            mapping_reuse_unavailable?: components["schemas"]["MappingReuseReason"] | null;
            row_summary?: components["schemas"]["RowSummary"] | null;
            /**
             * Rows
             * @default 0
             */
            rows: number;
            saved_mapping?: components["schemas"]["SavedMapping"] | null;
            split: components["schemas"]["Split"];
            status: components["schemas"]["JobStatus"];
            summary?: components["schemas"]["Summary"] | null;
        };
        /** RecordCheck */
        RecordCheck: {
            /** Batch */
            batch: string;
            /** Contrast */
            contrast: string;
            /** Failure */
            failure: string;
            /**
             * Kind
             * @constant
             */
            kind: "record";
            /** Pair */
            pair: string;
            preserve: components["schemas"]["Decision"];
            repair: components["schemas"]["Decision"];
            /** Revision */
            revision: number;
            /** Token */
            token: string;
        };
        /** RegressionCheck */
        RegressionCheck: {
            /** Batch */
            batch: string;
            /** Contrast */
            contrast: string;
            /** Current */
            current: boolean;
            /** Failure */
            failure: string;
            preserve: components["schemas"]["Decision"];
            repair: components["schemas"]["Decision"];
            result: components["schemas"]["Decision"];
            /** Revision */
            revision: number;
        };
        /** RegressionPair */
        RegressionPair: {
            /** Batches */
            batches: string[];
            /** Checks */
            checks: components["schemas"]["RegressionCheck"][];
            contrast: components["schemas"]["Example"];
            failure: components["schemas"]["Example"];
            /** Id */
            id: string;
            /** Previous */
            previous: components["schemas"]["RegressionRule"][];
            /** Reasons */
            reasons: {
                [key: string]: string;
            };
            /** Revision */
            revision: number;
            rule: components["schemas"]["RegressionRule"];
        };
        /** RegressionRule */
        RegressionRule: {
            /** Preserve */
            preserve: string;
            /** Repair */
            repair: string;
            /** Rule */
            rule: string;
        };
        /** RegressionState */
        RegressionState: {
            /** Batches */
            batches: components["schemas"]["SavedBatch"][];
            /** Examples */
            examples: components["schemas"]["Example"][];
            export?: components["schemas"]["PairExport"] | null;
            /** Pairs */
            pairs: components["schemas"]["RegressionPair"][];
            preview?: components["schemas"]["PairPreview"] | null;
        };
        /** Reply */
        Reply: {
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "reply";
        };
        /** Result */
        Result: {
            /** Reason */
            reason: string;
            /**
             * Status
             * @enum {string}
             */
            status: "Pass" | "Fail" | "Missing evidence" | "Check error";
        };
        /** ResumeTest */
        ResumeTest: {
            /** Approval */
            approval?: string | null;
            /** Comparison Approval */
            comparison_approval?: string | null;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "resume";
            /** Mode */
            mode: number;
            /** Test */
            test: number;
        };
        /** ReuseMapping */
        ReuseMapping: {
            response_confirmed: components["schemas"]["ConfirmedResponse"];
            /** Saved Revision */
            saved_revision: string;
        };
        /** Reveal */
        Reveal: {
            /** Execution */
            execution: string;
            /**
             * Kind
             * @constant
             */
            kind: "reveal";
            /** Mode */
            mode: number;
            /** Review Version */
            review_version: number;
            /** Rubric */
            rubric: number;
            /** Run */
            run: number;
        };
        /** RevealImages */
        RevealImages: {
            /**
             * Kind
             * @constant
             */
            kind: "reveal";
            /** Version */
            version: number;
        };
        /** RevealVerdicts */
        RevealVerdicts: {
            /** Batch */
            batch: string;
            /**
             * Kind
             * @constant
             */
            kind: "reveal";
            /**
             * Page
             * @default 1
             */
            page: number;
            /** Token */
            token: string;
        };
        /** @enum {string} */
        ReviewAction: "choose_field" | "replay" | "separate" | "choose_input";
        /** ReviewDecision */
        ReviewDecision: {
            /** Current */
            current: boolean;
            /** Decision */
            decision: ("replay" | "separate") | null;
            /**
             * Kind
             * @enum {string}
             */
            kind: "field" | "match" | "input";
            /** Label */
            label: string;
            /** Reason */
            reason: string;
            /** Step Id */
            step_id?: string | null;
            value: components["schemas"]["EvidenceValue"] | null;
        };
        ReviewField: components["schemas"]["EvidenceValue"] | ("missing" | "ambiguous" | "conflicting" | "unavailable" | "error");
        /** ReviewItem */
        ReviewItem: {
            /** Id */
            id: string;
            /** Revision */
            revision: number;
        };
        /** ReviewRun */
        ReviewRun: {
            /** Execution Id */
            execution_id: string | null;
            input: components["schemas"]["EvidenceValue"] | null;
            /** Item */
            item: string;
            outcome: components["schemas"]["EvidenceValue"] | null;
            /** Source */
            source: string;
        };
        /** ReviewState */
        ReviewState: {
            /** Groups */
            groups: {
                [key: string]: number[];
            };
            /** History */
            history: components["schemas"]["Label"][];
            /** Items */
            items: components["schemas"]["ReviewItem"][];
            /** Last Group */
            last_group: number | null;
            /** Modes */
            modes: components["schemas"]["Mode"][];
            /** Version */
            version: number;
        };
        /** ReviewSummary */
        ReviewSummary: {
            answer: components["schemas"]["ReviewField"];
            question: components["schemas"]["ReviewField"];
            /** Retry */
            retry: string | null;
        };
        /** RevisePair */
        RevisePair: {
            /**
             * Kind
             * @constant
             */
            kind: "revise";
            /** Pair */
            pair: string;
            /** Reason */
            reason: string;
            /** Revision */
            revision: number;
            rule: components["schemas"]["RegressionRule"];
        };
        /** @enum {string} */
        Role: "development" | "test";
        /** RowSummary */
        RowSummary: {
            /** Anonymous Rows */
            anonymous_rows: number;
            /** Duplicate Rows */
            duplicate_rows: number;
            /** Examples */
            examples: components["schemas"]["DuplicateRow"][];
            /** Executions */
            executions: number;
        };
        /** Rubric */
        Rubric: {
            /** Definition */
            definition: string;
            /** Failed */
            failed: string;
            /**
             * Fix
             * @enum {string}
             */
            fix: "None" | "Prompt" | "Tool";
            /** Name */
            name: string;
            /** Passed */
            passed: string;
            /** Predecessors */
            predecessors: number[];
            /** Rule */
            rule: string;
        };
        /** Run */
        Run: {
            /** Candidate */
            candidate: number;
            /** Completed */
            completed: number;
            /** Id */
            id: number;
            /** Predictions */
            predictions: components["schemas"]["Prediction"][];
            /** Problem */
            problem: string | null;
            /**
             * Status
             * @enum {string}
             */
            status: "running" | "complete" | "interrupted";
            /** Total */
            total: number;
        };
        /** SamplePlan */
        SamplePlan: {
            /** Failures */
            failures: number | ("infinite" | "too_large");
            /** Fits */
            fits: boolean;
            /** Passes */
            passes: number | ("infinite" | "too_large");
        };
        /** SamplingSelection */
        SamplingSelection: {
            /**
             * Method
             * @enum {string}
             */
            method: "unknown" | "challenge" | "random";
            population?: components["schemas"]["ProvenanceText"] | null;
            procedure?: components["schemas"]["ProcedureText"] | null;
        };
        /** SavedBatch */
        SavedBatch: {
            /** Attempts */
            attempts: number;
            /** Filename */
            filename: string;
            /** Id */
            id: string;
            /** Source */
            source: string;
            /** Versions */
            versions: {
                [key: string]: string;
            };
        };
        /** SavedMapping */
        SavedMapping: {
            /** Compatible */
            compatible: boolean;
            /** Metadata */
            metadata?: string[];
            /** New Fields */
            new_fields: number;
            /** Paths */
            paths: {
                [key: string]: string;
            };
            /** Revision */
            revision: string;
            /** Version */
            version: number;
        };
        /** SaveJudge */
        SaveJudge: {
            /** Approvals */
            approvals?: string[];
            /**
             * Kind
             * @constant
             */
            kind: "save";
            /** Mode */
            mode: number;
            /** Previous */
            previous: number;
            /** Reason */
            reason: string;
            /** Rubric */
            rubric: number;
            settings: components["schemas"]["Settings"];
        };
        /** SelectionProvenance */
        SelectionProvenance: {
            /**
             * Method
             * @enum {string}
             */
            method: "unknown" | "challenge" | "random";
            /** Owner Declared */
            owner_declared: boolean;
        };
        /** SetBudget */
        SetBudget: {
            elsewhere: components["schemas"]["Amount"];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "set";
            limit: components["schemas"]["Amount"];
            /** Month */
            month: string;
        };
        /** Settings */
        Settings: {
            /** Fields */
            fields: components["schemas"]["EvidenceField"][];
            /** Instructions */
            instructions: string;
            /** Rule */
            rule: components["schemas"]["Contains"] | components["schemas"]["Length"] | components["schemas"]["ToolErrors"] | components["schemas"]["Numbers"] | components["schemas"]["Measurements"] | components["schemas"]["Reply"] | components["schemas"]["AskModel"];
        };
        /** SharedReport */
        SharedReport: {
            coverage: components["schemas"]["Overlap"];
            deferred: components["schemas"]["Overlap"];
            false_alarms: components["schemas"]["Overlap"];
            misses: components["schemas"]["Overlap"];
        };
        /** Snapshot */
        Snapshot: {
            /** Approvals */
            approvals?: string[];
            /** Check Version */
            check_version: number;
            criteria: components["schemas"]["Criteria"];
            /** Output */
            output: string;
            settings: components["schemas"]["Settings"];
        };
        /** SourceField */
        SourceField: {
            /**
             * Field
             * @enum {string}
             */
            field: "input" | "answer";
            /** Path */
            path: string;
            /** Source */
            source: string;
            /** Token */
            token: string;
        };
        SourceText: string;
        /** @enum {string} */
        Split: "development" | "test" | "audit";
        /** StartImport */
        StartImport: {
            mapping?: components["schemas"]["MappingChoices"] | null;
            origin?: components["schemas"]["ProvenanceText"] | null;
            selection?: components["schemas"]["SamplingSelection"] | null;
            source: components["schemas"]["SourceText"];
            /** @default development */
            split: components["schemas"]["Split"];
            /** Template */
            template?: {
                [key: string]: components["schemas"]["JsonValue"];
            } | null;
            versions?: components["schemas"]["ProducerVersions"] | null;
        };
        /** StartTest */
        StartTest: {
            /** Approval */
            approval?: string | null;
            /** Approvals */
            approvals: string[];
            /** Candidate */
            candidate: number;
            /** Compare */
            compare?: number | null;
            /** Comparison Approval */
            comparison_approval?: string | null;
            /**
             * Confirmed
             * @constant
             */
            confirmed: true;
            /** Digest */
            digest: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            kind: "start";
            /** Mode */
            mode: number;
            plan: components["schemas"]["BlindPlan"];
        };
        /** Summary */
        Summary: {
            /** Conflicting */
            conflicting: number;
            /** Enriched */
            enriched: number;
            /** New */
            new: number;
            /** Replay */
            replay: boolean;
            /** Restricted */
            restricted: number;
            /** Unchanged */
            unchanged: number;
            /** Unresolved */
            unresolved: number;
        };
        /** ToolErrorRange */
        ToolErrorRange: {
            /** Maximum */
            maximum: number | null;
            /** Minimum */
            minimum: number;
        };
        /** ToolErrors */
        ToolErrors: {
            /** Allowed */
            allowed: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            check: "tool_errors";
        };
        /** @enum {string} */
        ToolFlag: "failed" | "missing" | "empty" | "truncated";
        /** ToolResult */
        ToolResult: {
            arguments: components["schemas"]["Json"];
            /** Failed */
            failed: boolean;
            result: components["schemas"]["Json"];
            /** Tool */
            tool: string | null;
        };
        /** TraceEvidence */
        TraceEvidence: {
            /** Elapsed Ns */
            elapsed_ns: string | null;
            /** Model Calls */
            model_calls: number;
            /** Spans */
            spans: components["schemas"]["TraceSpan"][];
            /** Truncated */
            truncated: boolean;
            /** Unlinked Log Evidence */
            unlinked_log_evidence: components["schemas"]["TraceSpan"][];
            /** Unlinked Logs */
            unlinked_logs: number;
        };
        /** TraceSpan */
        TraceSpan: {
            /** Conflict Values */
            conflict_values: {
                [key: string]: components["schemas"]["TraceValue"][];
            };
            /** Conflicts */
            conflicts: string[];
            /** Fields */
            fields: {
                [key: string]: string;
            };
            /** Id */
            id: string | null;
            /** Name */
            name: string | null;
            operation: components["schemas"]["Operation"];
            /** Tool Flags */
            tool_flags: components["schemas"]["ToolFlag"][];
        };
        /** TraceValue */
        TraceValue: {
            kind: components["schemas"]["ValueKind"];
            /** Text */
            text: string;
        };
        /** Transition */
        Transition: {
            /** Approval */
            approval?: string | null;
            /** Batch */
            batch: string;
            /** Candidate */
            candidate: number;
            /**
             * Kind
             * @enum {string}
             */
            kind: "freeze" | "quote" | "run";
            /** Mode */
            mode: number;
            /** Rubric */
            rubric: number;
        };
        /** Undo */
        Undo: {
            /**
             * Kind
             * @constant
             */
            kind: "undo";
            /** Target */
            target: number;
            /** Version */
            version: number;
        };
        /** @enum {string} */
        ValueKind: "null" | "boolean" | "integer" | "number" | "string" | "object" | "array";
        /** VerdictBatch */
        VerdictBatch: {
            /** Filename */
            filename: string;
            /** Id */
            id: string;
            /** Remaining */
            remaining: number;
            /** Source */
            source: string;
            /** Token */
            token: string;
            /** Total */
            total: number;
        };
        /** VerdictReport */
        VerdictReport: {
            /** Batch */
            batch: string;
            /** More */
            more: boolean;
            /** Page */
            page: number;
            /** Rows */
            rows: components["schemas"]["ExternalResult"][];
            /** Summaries */
            summaries: components["schemas"]["VerdictSummary"][];
        };
        /** VerdictSummary */
        VerdictSummary: {
            /**
             * Errors
             * @default 0
             */
            errors: number;
            /**
             * Failures
             * @default 0
             */
            failures: number;
            /**
             * False Alarms
             * @default 0
             */
            false_alarms: number;
            /**
             * Graded
             * @default 0
             */
            graded: number;
            /**
             * Misses
             * @default 0
             */
            misses: number;
            /**
             * Passes
             * @default 0
             */
            passes: number;
            /**
             * Stale
             * @default 0
             */
            stale: number;
            /**
             * Ungraded
             * @default 0
             */
            ungraded: number;
            /** Version */
            version: string | null;
        };
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    available_batches_api_batches_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SavedBatch"][];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    update_blind_test_api_blind_tests_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ListTests"] | components["schemas"]["QuoteTest"] | components["schemas"]["StartTest"] | components["schemas"]["ResumeTest"] | components["schemas"]["OpenInput"] | components["schemas"]["LabelInput"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BlindTests"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    sample_size_api_blind_tests_plan_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PlanningLimits"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SamplePlan"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    update_budget_api_budget_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ReadBudget"] | components["schemas"]["SetBudget"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["BudgetState"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    compare_runs_api_compare_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Compare"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Comparison"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    inspect_runs_api_compare_evidence_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["InspectPair"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Difference"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    imported_verdicts_api_external_verdicts_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ListVerdicts"] | components["schemas"]["RevealVerdicts"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ExternalVerdicts"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    list_images_api_images_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImageBatch"][];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    load_images_api_images__batch__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImageReview"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    label_image_api_images__batch__post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Decide"] | components["schemas"]["Undo"] | components["schemas"]["RevealImages"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImageReview"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    original_image_api_images__batch___item__file_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                batch: string;
                item: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    import_detection_api_images_detection_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_import_detection_api_images_detection_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImageReview"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    import_generated_api_images_generated_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "multipart/form-data": components["schemas"]["Body_import_generated_api_images_generated_post"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImageReview"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    start_api_imports_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartImport"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    status_api_imports__key__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    cancel_api_imports__key__delete: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    confirm_api_imports__key__confirm_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    upload_api_imports__key__file_put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/octet-stream": string;
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    map_file_api_imports__key__mapping_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["MapImport"] | components["schemas"]["ReuseMapping"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Receipt"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    items_api_items_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Items"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    item_api_items__key__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["DevelopmentItem"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    item_history_api_items__key__history_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EvidenceHistory"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    item_history_entry_api_items__key__history__entry__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                entry: string;
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["HistoricalEvidence"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    item_review_api_items__key__review_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EvidenceReview"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    save_evidence_review_api_items__key__review_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                key: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["EvidenceDecision"];
            };
        };
        responses: {
            /** @description Successful Response */
            204: {
                headers: {
                    [name: string]: unknown;
                };
                content?: never;
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    search_api_items_search_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ItemSearch"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ItemPage"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    update_judge_api_judges_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Inspect"] | components["schemas"]["PreviewJudge"] | components["schemas"]["SaveJudge"] | components["schemas"]["Transition"] | components["schemas"]["Reveal"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["JudgeState"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    regression_cases_api_regressions_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ListPairs"] | components["schemas"]["CreatePair"] | components["schemas"]["RevisePair"] | components["schemas"]["ExportPair"] | components["schemas"]["PreviewPair"] | components["schemas"]["RecordCheck"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RegressionState"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
    update_review_api_review_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["Open"] | components["schemas"]["Decide"] | components["schemas"]["Define"] | components["schemas"]["Group"] | components["schemas"]["Undo"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewState"];
                };
            };
            /** @description Unauthorized */
            401: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Forbidden */
            403: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Not Found */
            404: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Conflict */
            409: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Content Too Large */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unsupported Media Type */
            415: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Unprocessable Content */
            422: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
            /** @description Service Unavailable */
            503: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProblemResponse"];
                };
            };
        };
    };
}
