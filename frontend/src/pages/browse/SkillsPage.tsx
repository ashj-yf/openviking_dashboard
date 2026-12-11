import { useState } from "react";
import { Alert, Button, Space, Spin, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { Drawer } from "antd";
import { useQuery } from "@tanstack/react-query";
import { browseApi, type BrowseSkillItem } from "@/api/browse";
import { useAuth } from "@/auth/auth-context";
import { fmtDateTime } from "@/utils/datetime";
import { AsUserBar } from "./components/AsUserBar";

/**
 * Skills 页（BRW 数据看板）：OV 技能列表 + 详情 Drawer。
 *
 * OV 响应字段未真机固化：列取值逐字段容错（name||title 回退，缺失列显 —），
 * 未知字段不做类型锁死；SKILL.md 内容按纯文本 <pre> 预渲染，不引入 markdown 依赖。
 */

/** 真机 v0.5.5 形状：{root_uris, skills:[...], total}（2026-12-11 抓包）；数组形态亦兼容。 */
function normalizeSkills(data: unknown): BrowseSkillItem[] {
  if (Array.isArray(data)) return data as BrowseSkillItem[];
  if (data && typeof data === "object") {
    const wrapped = data as Record<string, unknown>;
    for (const key of ["skills", "items", "data"]) {
      const value = wrapped[key];
      if (Array.isArray(value)) return value as BrowseSkillItem[];
    }
  }
  return [];
}

/** 从透传条目容错取展示名：name 优先，title 回退；两者皆缺显 —。 */
function skillName(item: BrowseSkillItem): string {
  if (typeof item["name"] === "string" && item["name"]) return item["name"];
  if (typeof item["title"] === "string" && item["title"]) return item["title"];
  return "—";
}

function skillDescription(item: BrowseSkillItem): string {
  const value = item["description"];
  return typeof value === "string" && value ? value : "—";
}

function skillUpdatedAt(item: BrowseSkillItem): string {
  const value = item["updated_at"] ?? item["updated"] ?? item["modified_at"];
  if (typeof value !== "string" || !value) return "—";
  return fmtDateTime(value);
}

/** 详情透传对象容错取 SKILL.md 纯文本（content/text/body 依次回退）。 */
function skillContent(detail: Record<string, unknown>): string | null {
  for (const key of ["content", "text", "body"]) {
    const value = detail[key];
    if (typeof value === "string" && value) return value;
  }
  return null;
}

function SkillsDrawer({
  open,
  skillName: name,
  asUserId,
  onClose,
}: {
  open: boolean;
  skillName: string | null;
  asUserId: number | null;
  onClose: () => void;
}) {
  // F1（B2 评审）：代看视角必须随详情请求透传（skills 属用户空间资源），
  // 否则代看主路径读到本人数据/404；视角入 query key 保证切换后重查。
  const detailQuery = useQuery({
    queryKey: ["browseSkillDetail", name, asUserId],
    queryFn: () =>
      browseApi.skillDetail(name ?? "", {
        include_content: true,
        include_source: true,
        as_user_id: asUserId ?? undefined,
      }),
    enabled: open && name !== null,
    retry: false,
  });

  const detail = detailQuery.data ?? null;
  const content = detail ? skillContent(detail) : null;
  const description = detail ? skillDescription(detail) : null;

  return (
    <Drawer
      open={open}
      onClose={onClose}
      title={name ? `技能详情 · ${name}` : "技能详情"}
      width={560}
      destroyOnClose
    >
      {detailQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message={detailQuery.error.message}
          action={
            <Button size="small" danger onClick={() => void detailQuery.refetch()}>
              重试
            </Button>
          }
        />
      ) : detailQuery.isLoading ? (
        <Spin />
      ) : (
        <Space direction="vertical" style={{ width: "100%" }} size={12}>
          {description !== "—" && <Typography.Paragraph>{description}</Typography.Paragraph>}
          {content !== null ? (
            // SKILL.md 纯文本预渲染：不引入 markdown 依赖（B2 纪律）。
            <pre style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", margin: 0 }}>
              {content}
            </pre>
          ) : (
            <Typography.Text type="secondary">无 SKILL.md 内容</Typography.Text>
          )}
        </Space>
      )}
    </Drawer>
  );
}

export function SkillsPage() {
  const { me } = useAuth();
  const [detailName, setDetailName] = useState<string | null>(null);
  const [asUserId, setAsUserId] = useState<number | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const skillsQuery = useQuery({
    queryKey: ["browseSkills", asUserId],
    queryFn: () => browseApi.skills({ as_user_id: asUserId }),
  });

  const columns: ColumnsType<BrowseSkillItem> = [
    { title: "名称", key: "name", render: (_, item) => skillName(item) },
    { title: "描述", key: "description", render: (_, item) => skillDescription(item) },
    { title: "更新时间", key: "updated_at", render: (_, item) => skillUpdatedAt(item) },
    {
      title: "操作",
      key: "actions",
      render: (_, item) => {
        // F7（B2 评审）：name 缺失即无法定位技能详情端点（title 不是资源名），
        // 不给可点击入口，避免必然 404 与空详情。
        const requestName =
          typeof item["name"] === "string" && item["name"] ? item["name"] : null;
        return (
          <Button
            size="small"
            disabled={requestName === null}
            title={requestName === null ? "该条目缺少技能名，无法打开详情" : undefined}
            onClick={() => {
              setDetailName(requestName);
              setDrawerOpen(true);
            }}
          >
            详情
          </Button>
        );
      },
    },
  ];

  return (
    <>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Skills
      </Typography.Title>
      <AsUserBar value={asUserId} onChange={setAsUserId} view={{ role: me?.role }} />
      {skillsQuery.isError && (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
          message={skillsQuery.error.message}
          action={
            <Button size="small" danger onClick={() => void skillsQuery.refetch()}>
              重试
            </Button>
          }
        />
      )}
      <Table<BrowseSkillItem>
        columns={columns}
        dataSource={normalizeSkills(skillsQuery.data)}
        loading={skillsQuery.isLoading}
        pagination={false}
      />
      <SkillsDrawer
        open={drawerOpen}
        skillName={detailName}
        asUserId={asUserId}
        onClose={() => setDrawerOpen(false)}
      />
    </>
  );
}
