import { useState } from "react";
import { Alert, Button, Collapse, Drawer, Space, Spin, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import {
  browseApi,
  type BrowseSession,
  type BrowseSessionDetail,
} from "@/api/browse";
import { useAuth } from "@/auth/auth-context";
import { AsUserBar } from "@/pages/browse/components/AsUserBar";
import { fmtDateTime } from "@/utils/datetime";

// BRW Sessions 页（B3）：会话列表 → 详情只读时间线（详情+context 组装，
// messages 端点仅 POST 写不接，Q10 拍板）；context 区与 tool-results 默认折叠。
// 代看视角条复用 B2 的 AsUserBar——B2 尚未落盘，联调在 B4 收口。

/** 真机 v0.5.5 会话主键：session_id 优先，id 回退（2026-12-11 抓包）。 */
function sessionIdOf(session: BrowseSession): string | null {
  for (const key of ["session_id", "id"]) {
    const value = session[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return null;
}

/** 真机会话标题：title 缺失时取 uri 尾段，再回退主键。 */
function sessionTitle(session: BrowseSession): string {
  if (typeof session.title === "string" && session.title.length > 0) return session.title;
  if (typeof session.uri === "string" && session.uri.length > 0) {
    const tail = session.uri.split("/").filter(Boolean).pop();
    if (tail) return tail;
  }
  const id = sessionIdOf(session);
  return id ?? "(未命名会话)";
}

function sessionTime(session: BrowseSession): string {
  const value = session.updated_at ?? session.mod_time ?? session.created_at;
  return fmtDateTime((value as string | null | undefined) ?? null);
}

/** 单条消息正文：content 字符串优先；真机形态为 parts[].text（2026-12-11 抓包）。 */
function messageText(message: Record<string, unknown>): string {
  if (typeof message.content === "string" && message.content.length > 0) {
    return message.content;
  }
  const parts = message.parts;
  if (Array.isArray(parts)) {
    const texts = parts
      .map((part) => {
        if (typeof part === "string") return part;
        if (part && typeof part === "object") {
          const value = (part as Record<string, unknown>)["text"];
          return typeof value === "string" ? value : "";
        }
        return "";
      })
      .filter((text) => text.length > 0);
    if (texts.length > 0) return texts.join("\n");
  }
  return JSON.stringify(message, null, 2);
}

/**
 * 时间线消息来源（真机 v0.5.5 契约差异，2026-12-11 终端复核）：
 * ``GET /sessions/{id}`` 只返回元数据（message_count 等），消息在
 * ``GET /sessions/{id}/context`` 的 ``messages[].parts[].text``；detail.messages 兼容保留。
 */
function detailMessages(
  detail: BrowseSessionDetail | undefined,
  context: Record<string, unknown> | undefined,
): Array<{ role: string; content: string; created_at: string | null; index: number }> {
  const detailMessages_ = Array.isArray(detail?.messages) ? detail.messages : [];
  const contextMessages = Array.isArray(context?.messages)
    ? (context.messages as Array<Record<string, unknown>>)
    : [];
  const messages: Array<Record<string, unknown>> = [...detailMessages_, ...contextMessages];
  if (messages.length === 0) return [];
  return messages.map((message, index) => ({
    role: typeof message.role === "string" ? message.role : "unknown",
    content: messageText(message),
    created_at: typeof message.created_at === "string" ? message.created_at : null,
    // index 仅用于稳定 key，避免 role/time 全同导致 React key 冲突。
    index,
  }));
}

/** OV 透传字段容错：tool-results 行的展示字段宽匹配。 */
function toolResultText(item: Record<string, unknown>): string {
  for (const key of ["content", "result", "output", "text"]) {
    const value = item[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return JSON.stringify(item, null, 2);
}

function toolResultLabel(item: Record<string, unknown>, index: number): string {
  for (const key of ["tool", "name", "id"]) {
    const value = item[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return `结果 #${index + 1}`;
}

/** tool-results 真机形状：{tool_results:[...]} 包装；数组形态兼容（2026-12-11 抓包）。 */
function extractToolResults(data: unknown): Record<string, unknown>[] {
  if (Array.isArray(data)) return data as Record<string, unknown>[];
  if (data && typeof data === "object") {
    const wrapped = data as Record<string, unknown>;
    for (const key of ["tool_results", "results", "items"]) {
      const value = wrapped[key];
      if (Array.isArray(value)) return value as Record<string, unknown>[];
    }
  }
  return [];
}

function contextText(context: Record<string, unknown> | undefined): string {
  if (!context || typeof context !== "object") return "";
  for (const key of ["content", "abstract", "overview", "text"]) {
    const value = context[key];
    if (typeof value === "string" && value.length > 0) return value;
  }
  return JSON.stringify(context, null, 2);
}

const ROLE_COLORS: Record<string, string> = {
  user: "blue",
  assistant: "green",
};

export function SessionsPage() {
  const { me } = useAuth();
  // 代看视角（B2 AsUserBar）：受控组件，value 变化经 query key 自动重查。
  const [asUserId, setAsUserId] = useState<number | null>(null);
  const viewOpts = asUserId !== null ? { as_user_id: asUserId } : undefined;
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const listQuery = useQuery({
    queryKey: ["browseSessions", asUserId],
    queryFn: () => browseApi.sessionList(viewOpts),
  });

  const detailQuery = useQuery({
    queryKey: ["browseSessionDetail", selectedId, asUserId],
    queryFn: () => browseApi.sessionDetail(selectedId!, viewOpts),
    enabled: selectedId !== null,
  });

  const contextQuery = useQuery({
    queryKey: ["browseSessionContext", selectedId, asUserId],
    queryFn: () => browseApi.sessionContext(selectedId!, viewOpts),
    enabled: selectedId !== null,
  });

  const toolResultsQuery = useQuery({
    queryKey: ["browseSessionToolResults", selectedId, asUserId],
    queryFn: () => browseApi.sessionToolResults(selectedId!, viewOpts),
    enabled: selectedId !== null,
  });

  const rows: BrowseSession[] = Array.isArray(listQuery.data) ? listQuery.data : [];
  const messages = detailMessages(detailQuery.data, contextQuery.data);
  const toolResults = extractToolResults(toolResultsQuery.data);

  const columns: ColumnsType<BrowseSession> = [
    {
      title: "名称",
      key: "title",
      render: (_, session) => (
        <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={() => setSelectedId(sessionIdOf(session))}>
          {sessionTitle(session)}
        </Button>
      ),
    },
    { title: "时间", key: "time", width: 170, render: (_, session) => sessionTime(session) },
    {
      title: "状态",
      dataIndex: "status",
      width: 120,
      render: (value: unknown) =>
        typeof value === "string" && value.length > 0 ? <Tag>{value}</Tag> : "—",
    },
  ];

  const listError = listQuery.error instanceof Error ? listQuery.error.message : null;

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        会话记录
      </Typography.Title>
      {/* 代看视角条（B2 AsUserBar）：admin/team_admin 可见，user 不渲染（组件内判定）。 */}
      <AsUserBar value={asUserId} onChange={setAsUserId} view={{ role: me?.role }} />
      {listError && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={listError}
          action={
            <Button size="small" danger onClick={() => listQuery.refetch()}>
              重试
            </Button>
          }
        />
      )}
      <Table
        rowKey={(session) => sessionIdOf(session) ?? sessionTitle(session)}
        loading={listQuery.isLoading}
        columns={columns}
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: "暂无会话" }}
        onRow={(session) => ({
          onClick: () => setSelectedId(sessionIdOf(session)),
          style: { cursor: "pointer" },
        })}
      />

      <Drawer
        open={selectedId !== null}
        title={detailQuery.data ? sessionTitle(detailQuery.data) : "会话详情"}
        width={640}
        onClose={() => setSelectedId(null)}
      >
        {detailQuery.isLoading && <Spin />}
        {detailQuery.error instanceof Error && (
          <Alert type="error" showIcon message={detailQuery.error.message} />
        )}
        {messages.length > 0 && (
          <div data-testid="session-timeline" style={{ marginBottom: 16 }}>
            {messages.map((message) => (
              <div key={`${message.role}-${message.index}`} style={{ marginBottom: 12 }}>
                <Space>
                  <Tag color={ROLE_COLORS[message.role] ?? "default"}>{message.role}</Tag>
                  {message.created_at && (
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {fmtDateTime(message.created_at)}
                    </Typography.Text>
                  )}
                </Space>
                <div style={{ marginInlineStart: 8 }}>
                  <Typography.Text>{message.content}</Typography.Text>
                </div>
              </div>
            ))}
          </div>
        )}
        <Collapse
          items={[
            {
              key: "context",
              label: "上下文",
              children: contextQuery.isLoading ? (
                <Spin />
              ) : contextQuery.error instanceof Error ? (
                // F3（B3 评审）：请求失败与「空」区分，不能静默呈空 body。
                <Alert type="error" showIcon message={contextQuery.error.message} />
              ) : (
                <pre
                  style={{
                    background: "#fafafa",
                    border: "1px solid #f0f0f0",
                    borderRadius: 6,
                    padding: 12,
                    overflow: "auto",
                    whiteSpace: "pre-wrap",
                    wordBreak: "break-all",
                  }}
                >
                  {contextText(contextQuery.data)}
                </pre>
              ),
            },
            {
              key: "tool-results",
              label: `工具结果${toolResults.length > 0 ? `（${toolResults.length}）` : ""}`,
              children: toolResultsQuery.isLoading ? (
                <Spin />
              ) : toolResultsQuery.error instanceof Error ? (
                // F3（B3 评审）：失败不得误显「无工具结果」，错误态单独呈现。
                <Alert type="error" showIcon message={toolResultsQuery.error.message} />
              ) : toolResults.length === 0 ? (
                <Typography.Text type="secondary">无工具结果</Typography.Text>
              ) : (
                <Collapse
                  items={toolResults.map((item, index) => {
                    const record = (item ?? {}) as Record<string, unknown>;
                    return {
                      key: String(index),
                      label: toolResultLabel(record, index),
                      children: (
                        <pre
                          style={{
                            background: "#fafafa",
                            border: "1px solid #f0f0f0",
                            borderRadius: 6,
                            padding: 12,
                            overflow: "auto",
                            whiteSpace: "pre-wrap",
                            wordBreak: "break-all",
                          }}
                        >
                          {toolResultText(record)}
                        </pre>
                      ),
                    };
                  })}
                />
              ),
            },
          ]}
        />
      </Drawer>
    </>
  );
}
