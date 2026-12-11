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

function sessionTitle(session: BrowseSession): string {
  if (typeof session.title === "string" && session.title.length > 0) return session.title;
  if (typeof session.id === "string" && session.id.length > 0) return session.id;
  return "(未命名会话)";
}

function sessionTime(session: BrowseSession): string {
  return fmtDateTime((session.updated_at ?? session.created_at) ?? null);
}

function detailMessages(detail: BrowseSessionDetail | undefined): Array<{
  role: string;
  content: string;
  created_at: string | null;
  index: number;
}> {
  const messages = detail?.messages;
  if (!Array.isArray(messages)) return [];
  return messages.map((message, index) => ({
    role: typeof message.role === "string" ? message.role : "unknown",
    content:
      typeof message.content === "string"
        ? message.content
        : JSON.stringify(message, null, 2),
    created_at:
      typeof message.created_at === "string" ? message.created_at : null,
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
  const messages = detailMessages(detailQuery.data);
  const toolResults = Array.isArray(toolResultsQuery.data) ? toolResultsQuery.data : [];

  const columns: ColumnsType<BrowseSession> = [
    {
      title: "名称",
      key: "title",
      render: (_, session) => (
        <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={() => setSelectedId(session.id ?? null)}>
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
        rowKey={(session) => (typeof session.id === "string" ? session.id : sessionTitle(session))}
        loading={listQuery.isLoading}
        columns={columns}
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: "暂无会话" }}
        onRow={(session) => ({
          onClick: () => setSelectedId(typeof session.id === "string" ? session.id : null),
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
