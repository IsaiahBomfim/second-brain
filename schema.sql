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
-- Stage 7 additions: the "second brain" app
-- ============================================================================

-- Companies, one row each. name_key is the normalized name ("fidelity" for
-- "Fidelity Investments, Inc.") so spellings don't create duplicates.
create table if not exists companies (
    id         bigint generated always as identity primary key,
    name       text not null,
    name_key   text not null unique,
    industry   text,
    is_target  boolean not null default false,   -- in TARGET_COMPANIES
    created_at timestamptz not null default now()
);

alter table people add column if not exists company_id bigint references companies (id) on delete set null;
alter table people add column if not exists role text;   -- "Data Engineer at Fidelity"

-- Every touchpoint with a person: their messages, your replies, chats, calls...
-- source_message_id = the Gmail id for interactions that came from an email, so
-- the same email never becomes two interactions.
create table if not exists interactions (
    id                bigint generated always as identity primary key,
    person_id         bigint references people (id) on delete cascade,
    company_id        bigint references companies (id) on delete set null,
    type              text not null,
    date              date not null,
    summary           text,
    source_message_id text,
    created_at        timestamptz not null default now()
);
alter table interactions drop constraint if exists interactions_type_check;
alter table interactions add constraint interactions_type_check check (type in (
    'email_in', 'linkedin_message', 'coffee_chat', 'call', 'event',
    'application_update', 'note', 'reply_sent', 'connection', 'other'));
create unique index if not exists interactions_source_message on interactions (source_message_id)
    where source_message_id is not null;
create index if not exists interactions_person_date on interactions (person_id, date desc);

-- Free-form notes about a person or a company.
create table if not exists notes (
    id         bigint generated always as identity primary key,
    person_id  bigint references people (id) on delete cascade,
    company_id bigint references companies (id) on delete cascade,
    text       text not null,
    created_at timestamptz not null default now()
);

-- Job and internship applications (filled in by part e).
create table if not exists applications (
    id                 bigint generated always as identity primary key,
    company_id         bigint references companies (id) on delete set null,
    role               text not null,
    location           text,
    status             text not null default 'applied' check (status in
        ('applied', 'assessment', 'interview', 'offer', 'rejected', 'withdrawn', 'ghosted')),
    applied_date       date,
    last_update_date   date,
    next_step          text,
    next_step_due      date,
    portal_link        text,
    source_message_ids text[] not null default '{}',
    created_at         timestamptz not null default now()
);

-- One briefing per day, saved by the morning run so the app can show it.
create table if not exists briefings (
    id         bigint generated always as identity primary key,
    date       date not null unique,
    subject    text not null,
    text       text not null,
    emailed    boolean not null default false,
    created_at timestamptz not null default now()
);

-- The day's going-cold list with Claude's check-in lines, shown on the app's Today page.
alter table briefings add column if not exists reconnect jsonb not null default '[]';

-- Snoozed tasks stay hidden (from the briefing and app) until this date.
alter table tasks add column if not exists snoozed_until date;

-- ============================================================================
-- Part e: job applications
-- ============================================================================

-- What triage found about job applications in each email.
alter table messages add column if not exists is_application_update boolean;
alter table messages add column if not exists application_company text;
alter table messages add column if not exists application_role text;
alter table messages add column if not exists application_status text;
alter table messages add column if not exists next_step text;
alter table messages add column if not exists next_step_due date;
alter table messages add column if not exists portal_link text;

-- The furthest an application got (applied < assessment < interview < offer), so
-- "interview rate" still counts an interview that later ended in a rejection.
alter table applications add column if not exists furthest_status text not null default 'applied';
create index if not exists applications_company on applications (company_id);

-- Notes can be about an application, and tasks can belong to one (an assessment, an interview).
alter table notes add column if not exists application_id bigint references applications (id) on delete cascade;
alter table tasks add column if not exists application_id bigint references applications (id) on delete set null;

-- ============================================================================
-- Brain v2: LinkedIn connections and topics
-- ============================================================================

-- Each person's LinkedIn profile (from the Connections.csv import); one person per profile.
alter table people add column if not exists linkedin_url text;
create unique index if not exists people_linkedin_url_unique on people (lower(linkedin_url))
    where linkedin_url is not null;

-- Topics Claude tags people with ("Data analytics", "Sports"), 1-3 per person.
create table if not exists topics (
    id         bigint generated always as identity primary key,
    name       text not null,
    name_key   text not null unique,      -- "data analytics", so spellings don't duplicate
    created_at timestamptz not null default now()
);
create table if not exists person_topics (
    person_id bigint not null references people (id) on delete cascade,
    topic_id  bigint not null references topics (id) on delete cascade,
    primary key (person_id, topic_id)
);
-- A fingerprint of what each person's topics were based on (role, company, notes,
-- message summaries). Claude only looks at a person again when it changes.
create table if not exists topic_sources (
    person_id    bigint primary key references people (id) on delete cascade,
    fingerprint  text not null,
    extracted_at timestamptz not null default now()
);

alter table topics        enable row level security;
alter table person_topics enable row level security;
alter table topic_sources enable row level security;

alter table companies    enable row level security;
alter table interactions enable row level security;
alter table notes        enable row level security;
alter table applications enable row level security;
alter table briefings    enable row level security;

-- ============================================================================
-- First-time experience
-- ============================================================================

-- One row per person who has logged in to the app: when they first saw the welcome
-- screen, so it only shows once. Holds the login email only, never any other data.
create table if not exists user_state (
    email       text primary key,            -- lowercased login email
    welcomed_at timestamptz not null default now()
);
alter table user_state enable row level security;
-- Your weekly networking goal (Today page); empty means config.py's WEEKLY_CHAT_GOAL.
alter table user_state add column if not exists weekly_chat_goal int
    check (weekly_chat_goal between 1 and 20);

-- ============================================================================
-- Internship finder
-- ============================================================================

-- Your search profile (one row per login). Skills and experience can come from your
-- resume, but the resume file itself is never stored.
create table if not exists profiles (
    email            text primary key,            -- lowercased login email
    name             text,
    school           text,
    majors           text[] not null default '{}',
    grad_year        int,
    roles            text[] not null default '{}',   -- "Data Analyst", "Sports Analytics"
    industries       text[] not null default '{}',
    locations        text[] not null default '{}',   -- "Boston, MA"
    remote_ok        boolean not null default false,
    target_companies text[] not null default '{}',
    skills           text[] not null default '{}',
    experience       jsonb not null default '[]',    -- [{title, organization, dates, highlights}]
    updated_at       timestamptz not null default now()
);
alter table profiles enable row level security;

-- Open internships (and a few entry-level roles) from company job boards (Greenhouse,
-- Lever), community lists on GitHub and, optionally, Adzuna. Refreshed every morning.
-- One row per company + role, however many sources list it (dedupe_key). closed_at is
-- set when the role disappears from every source that had it.
create table if not exists listings (
    id          bigint generated always as identity primary key,
    dedupe_key  text not null unique,            -- "cargurus|data science intern"
    company     text not null,
    company_id  bigint references companies (id) on delete set null,
    title       text not null,
    locations   text[] not null default '{}',
    remote      boolean not null default false,
    url         text,                             -- where to apply
    description text,                             -- plain text, from the job board
    level       text,                             -- 'internship' or 'entry'
    category    text,                             -- "Software Engineering", "Data Science, AI & ML"
    source      text,                             -- whose details are shown: greenhouse, lever, github, adzuna
    feeds       text[] not null default '{}',     -- every source that lists it ("lever:whoop")
    posted_date date,
    deadline    date,
    first_seen  date not null default current_date,
    last_seen   date not null default current_date,
    closed_at   date,
    created_at  timestamptz not null default now()
);
create index if not exists listings_open on listings (closed_at, first_seen);
alter table listings enable row level security;

-- Which job board each watched company uses, found by trying its name (ats is null
-- when none was found; looked up again after BOARD_RECHECK_DAYS).
create table if not exists job_boards (
    company_key text primary key,                 -- network.company_key(name)
    company     text not null,
    ats         text,                             -- 'greenhouse', 'lever' or null
    slug        text,
    checked_at  date not null default current_date
);
alter table job_boards enable row level security;

-- Claude's 0-100 score and one-line reason for how well a listing fits your profile.
-- profile_hash says which version of your profile it was scored against; when you
-- edit your profile the old scores stop counting and listings are scored again.
create table if not exists listing_scores (
    listing_id   bigint primary key references listings (id) on delete cascade,
    profile_hash text not null,
    score        int not null,
    reason       text,
    model        text,
    scored_at    timestamptz not null default now()
);
alter table listing_scores enable row level security;

-- What you did with a listing on the Finder page: saved it (it's in Applications as
-- "interested") or dismissed it (hidden).
create table if not exists listing_actions (
    listing_id     bigint primary key references listings (id) on delete cascade,
    status         text not null check (status in ('saved', 'dismissed')),
    application_id bigint references applications (id) on delete set null,
    updated_at     timestamptz not null default now()
);
alter table listing_actions enable row level security;

-- Applications can be "interested" (saved from the finder, not applied yet), and know
-- which listing they came from.
alter table applications drop constraint if exists applications_status_check;
alter table applications add constraint applications_status_check check (status in
    ('interested', 'applied', 'assessment', 'interview', 'offer', 'rejected', 'withdrawn', 'ghosted'));
alter table applications add column if not exists listing_id bigint references listings (id) on delete set null;

-- The briefing's top matches, so a listing is only announced once.
alter table briefings add column if not exists matches jsonb not null default '[]';

-- ============================================================================
-- Security
-- ============================================================================

-- Row Level Security ON with no policies = nobody can read these tables through the
-- public API. Only the secret key (used by this app) bypasses it.
alter table messages enable row level security;
alter table people   enable row level security;
alter table tasks    enable row level security;

-- ============================================================================
-- Testing the app with other people
-- ============================================================================

-- Feedback from the 💬 Feedback button (any page, owner or viewer). Only the owner sees
-- the list (the Feedback page). Row Level Security is on, like every table here.
create table if not exists feedback (
    id         bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    email      text not null,                 -- lowercased login email of who sent it
    page       text,                          -- the page they were on, e.g. "Today"
    good       text check (char_length(good) <= 2000),       -- what's good
    confusing  text check (char_length(confusing) <= 2000),  -- what's confusing
    other      text check (char_length(other) <= 2000),      -- anything else
    check (coalesce(good, confusing, other) is not null)
);
alter table feedback enable row level security;

-- Errors anyone hit in the app (the friendly "Something went wrong" card logs them;
-- webapp/errors.py). Only the owner sees the list (the Error log page).
create table if not exists errors (
    id         bigint generated always as identity primary key,
    created_at timestamptz not null default now(),
    page       text,                          -- the page it happened on, e.g. "People"
    error      text not null,                 -- type and message, e.g. "KeyError: 'name'"
    details    text,                          -- the traceback (where in the code it broke)
    email      text,                          -- lowercased login email of who hit it
    demo       boolean not null default false -- true if it happened in demo mode
);
alter table errors enable row level security;

-- ============================================================================
-- One briefing per day
-- ============================================================================

-- The morning workflow can start more than once a day (two crons for daylight saving,
-- the cron-job.org backup, a late GitHub run). Each run claims the day here first; a
-- second run finds the claim and stops before reading Gmail or calling Claude.
create table if not exists briefing_sends (
    date       date primary key,                  -- the briefing's day (Eastern)
    started_at timestamptz not null default now(),
    sent_at    timestamptz,                       -- set once it's emailed; null = in progress
    run        text                               -- which run claimed it (a GitHub run link)
);
alter table briefing_sends enable row level security;
