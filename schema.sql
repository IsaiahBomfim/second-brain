-- Run this in Supabase: Dashboard -> SQL Editor -> New query -> paste -> Run.
-- It's safe to run again at any time: every statement checks before it changes
-- anything, so re-running it after a code update just adds what's new.

-- ============================================================================
-- Tables
-- ============================================================================

-- Every email we've triaged. gmail_id is UNIQUE, which is what stops the same
-- email from being processed (and paid for) twice.
create table if not exists messages (
    id                     bigint generated always as identity primary key,
    gmail_id               text not null unique,
    source                 text not null,               -- 'linkedin', 'school', ...
    sender                 text,                        -- sender's name
    sender_email           text,
    company                text,
    subject                text,
    received_at            timestamptz not null,
    raw_text               text,
    summary                text,
    action                 text,
    needs_reply            boolean not null default false,
    reply_by               date,
    priority               text check (priority in ('high', 'medium', 'low', 'ignore')),
    suggested_reply_opener text,
    created_at             timestamptz not null default now()
);

-- People you talk to. Filled in by the people / going-cold logic (stage 6).
create table if not exists people (
    id                bigint generated always as identity primary key,
    name              text not null,
    email             text,
    company           text,
    how_we_met        text,
    last_contact_date date,
    notes             text,
    importance        smallint not null default 1 check (importance between 1 and 3),
    created_at        timestamptz not null default now()
);
-- One row per email address (case-insensitive). LinkedIn people may have no email.
create unique index if not exists people_email_unique on people (lower(email)) where email is not null;

-- Things to do: reply to someone, accept a connection, attend an event, a to-do.
create table if not exists tasks (
    id          bigint generated always as identity primary key,
    description text not null,                       -- latest one-line summary
    person_id   bigint references people (id) on delete set null,  -- linked in stage 6
    gmail_id    text unique references messages (gmail_id) on delete cascade,  -- first email
    source      text not null,
    due         date,
    status      text not null default 'open' check (status in ('open', 'done')),
    created_at  timestamptz not null default now()
);

-- ============================================================================
-- Stage 4 additions (also upgrades a database created in stage 3)
-- ============================================================================

-- Event and to-do details on each message.
alter table messages add column if not exists task_title text;
alter table messages add column if not exists event_date date;
alter table messages add column if not exists event_time text;         -- "15:30"
alter table messages add column if not exists due_date   date;
alter table messages add column if not exists prep_notes text[] not null default '{}';

-- Allowed actions (replaces the stage 3 list, which had no event/todo).
alter table messages drop constraint if exists messages_action_check;
alter table messages add constraint messages_action_check
    check (action in ('reply', 'accept_connection', 'event', 'todo', 'read', 'none'));

-- Task details. merge_key says "which tasks are the same thing", e.g.
-- 'reply:debayan sen' or 'event:adamian tour'. A second email about the same
-- thing updates the existing open task instead of creating a duplicate.
alter table tasks add column if not exists title         text;
alter table tasks add column if not exists action        text;
alter table tasks add column if not exists merge_key     text;
alter table tasks add column if not exists priority      text;
alter table tasks add column if not exists event_time    text;
alter table tasks add column if not exists prep_notes    text[] not null default '{}';
alter table tasks add column if not exists reply_opener  text;
alter table tasks add column if not exists message_count integer not null default 1;

-- At most one OPEN task per merge_key (done tasks don't count).
create unique index if not exists tasks_open_merge_key on tasks (merge_key) where status = 'open';
create index if not exists tasks_open_due on tasks (due) where status = 'open';

-- ============================================================================
-- Stage 6 additions: people tracking
-- ============================================================================

-- name_key = cleaned, lowercased name ("william cannon"), used to match LinkedIn
-- senders who have no email address. last_nudged = last time this person was in
-- the "reconnect" section, so the same names don't repeat every morning.
alter table people add column if not exists name_key    text;
alter table people add column if not exists last_nudged date;
create index if not exists people_name_key on people (name_key);

-- Which person each message came from, plus what Claude said about the sender.
alter table messages add column if not exists person_id bigint references people (id) on delete set null;
alter table messages add column if not exists sender_is_person boolean;
alter table messages add column if not exists sender_role text;

-- ============================================================================
-- Security
-- ============================================================================

-- Row Level Security ON with no policies = nobody can read these tables through the
-- public API. Only the secret key (used by this app) bypasses it.
alter table messages enable row level security;
alter table people   enable row level security;
alter table tasks    enable row level security;
