// Modified for VibeMind (Flissel/rowboat vibemind): invokeTopicAgent forwards humanAvailable (human presence by origin).
import fs from 'node:fs';
import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('../analytics/posthog.js', () => ({ capture: vi.fn() }));
// The topic registry lives in a temp workdir; no org is configured.
vi.mock('../config/config.js', async () => {
    const nodeFs = await import('node:fs');
    const nodeOs = await import('node:os');
    const nodePath = await import('node:path');
    return { WorkDir: nodeFs.mkdtempSync(nodePath.join(nodeOs.tmpdir(), 'topic-agent-')) };
});
vi.mock('./orgs.js', () => ({ spacesMcpServerNameFor: () => null }));
const { sent, fakeSessions } = vi.hoisted(() => {
    const sent: Array<{ sessionId: string; config: Record<string, unknown> }> = [];
    const fakeSessions = {
        getSession: async () => ({}),
        createSession: async () => 'session-1',
        sendOrQueueMessage: async (sessionId: string, _input: unknown, config: Record<string, unknown>) => {
            sent.push({ sessionId, config });
            return { queued: false, turnId: 'turn-1' };
        },
    };
    return { sent, fakeSessions };
});
vi.mock('../di/lazy-resolve.js', () => ({ lazyResolve: async () => fakeSessions }));
import { WorkDir } from '../config/config.js';
import { buildInvocationMessage, invokeTopicAgent, mentionOrigin, threadOrigin } from './topic-agent.js';

const input = {
    orgId: 'org-1',
    spaceId: '01M07B68G1BQFP70TX5RPHJX89',
    threadRootId: '01M07ROOTAAAAAAAAAAAAAAAA1',
    threadLabel: 'should SSO jump the migration work?',
    spaceName: 'Roadboard',
    messageId: '01M07MSGAAAAAAAAAAAAAAAAA1',
    body: '@rowboat move SSO to P1',
};

describe('buildInvocationMessage', () => {
    it('is a one-line header (space, ids) plus the verbatim ask — nothing else', () => {
        const msg = buildInvocationMessage(input, 'spaces-rowboat-labs-dev');
        const lines = msg.split('\n');
        expect(lines).toHaveLength(2);
        expect(lines[0]).toBe(
            '[@rowboat in "Roadboard" · spaceId 01M07B68G1BQFP70TX5RPHJX89 · thread 01M07ROOTAAAAAAAAAAAAAAAA1 · message 01M07MSGAAAAAAAAAAAAAAAAA1]',
        );
        expect(lines[1]).toBe('@rowboat move SSO to P1');
    });

    it('carries NO thread content and NO procedure — the session pin (spaceThread) owns the procedure', () => {
        const msg = buildInvocationMessage(input, 'spaces-rowboat-labs-dev');
        expect(msg).not.toContain('--- recent topic messages');
        expect(msg).not.toContain('read_thread');
        expect(msg).not.toContain('post_message');
        expect(msg).not.toContain('Load the');
    });

    it('does not depend on the server name (the org rides the session pin)', () => {
        expect(buildInvocationMessage(input, null)).toBe(buildInvocationMessage(input, 'spaces-rowboat-labs-dev'));
    });
});

describe('mentionOrigin', () => {
    it('is the typed space_mention origin the activity feed keys on', () => {
        expect(mentionOrigin(input)).toEqual({
            kind: 'space_mention',
            orgId: 'org-1',
            spaceId: '01M07B68G1BQFP70TX5RPHJX89',
            threadRootId: '01M07ROOTAAAAAAAAAAAAAAAA1',
            messageId: '01M07MSGAAAAAAAAAAAAAAAAA1',
        });
    });
});

// VibeMind (human presence by origin): the host decides whether a human sent
// the mention; the topic agent passes that on to the session runtime.
describe('invokeTopicAgent: human presence', () => {
    const withModel = { ...input, options: { model: { provider: 'p', model: 'm' } } };
    beforeEach(() => {
        sent.length = 0;
    });
    afterAll(() => {
        fs.rmSync(WorkDir, { recursive: true, force: true });
    });

    it.each([true, false])('humanAvailable=%s reaches sendOrQueueMessage', async (humanAvailable) => {
        await invokeTopicAgent({ ...withModel, humanAvailable });
        expect(sent).toHaveLength(1);
        expect(sent[0].config.humanAvailable).toBe(humanAvailable);
    });

    it('without it, the config carries no humanAvailable (the sessions default applies)', async () => {
        await invokeTopicAgent(withModel);
        expect(sent).toHaveLength(1);
        expect('humanAvailable' in sent[0].config).toBe(false);
    });
});

describe('threadOrigin', () => {
    it('identifies the thread and carries the space name as a display fallback — no message id', () => {
        expect(threadOrigin(input)).toEqual({
            kind: 'space_thread',
            orgId: 'org-1',
            spaceId: '01M07B68G1BQFP70TX5RPHJX89',
            threadRootId: '01M07ROOTAAAAAAAAAAAAAAAA1',
            spaceName: 'Roadboard',
        });
    });
});
