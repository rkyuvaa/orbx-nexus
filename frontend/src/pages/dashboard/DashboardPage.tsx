import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Box, Grid, Card, CardContent, Typography, Skeleton, Chip, useTheme,
} from "@mui/material";
import ReceiptLong from "@mui/icons-material/ReceiptLong";
import PendingActions from "@mui/icons-material/PendingActions";
import Inventory2 from "@mui/icons-material/Inventory2";
import Factory from "@mui/icons-material/Factory";
import TrendingUp from "@mui/icons-material/TrendingUp";
import TrendingDown from "@mui/icons-material/TrendingDown";
import {
  ResponsiveContainer, XAxis, YAxis,
  Tooltip, BarChart, Bar, CartesianGrid, Legend,
} from "recharts";
import { alpha } from "@mui/material/styles";
import api from "../../api/client";
import { useAuthStore } from "../../store";
import { formatAmount, formatWeight } from "../../utils/format";

const ACCENT = "#00a86b";

interface DashboardData {
  today_vouchers: number;
  pending_bills: number;
  pending_inward: number;
  today_production: number;
  process_chart: { day: string; inward_qty: number; outward_qty: number; inward_weight: number; outward_weight: number }[];
  total_inward_weight: number;
  total_outward_weight: number;
  total_invoiced: number;
  total_collected: number;
}

/* Animated SVG performance ring — animates from 0 to pct on mount / data change */
function RingChart({
  size = 150, stroke = 13, pct, color, trackColor, centerTop, centerBottom, bottomLabel, subLabel,
}: {
  size?: number; stroke?: number; pct: number;
  color: string; trackColor: string;
  centerTop: string; centerBottom: string; bottomLabel: string; subLabel?: string;
}) {
  const [anim, setAnim] = useState(0);
  const r = (size - stroke) / 2;
  const circ = 2 * Math.PI * r;
  const clamped = Math.max(0, Math.min(100, pct));

  useEffect(() => {
    setAnim(0);
    const raf = requestAnimationFrame(() => {
      const t0 = performance.now();
      const dur = 1200;
      const tick = (t: number) => {
        const k = Math.min(1, (t - t0) / dur);
        const eased = 1 - Math.pow(1 - k, 3); // easeOutCubic
        setAnim(eased * clamped);
        if (k < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(raf);
  }, [clamped]);

  return (
    <Box sx={{ display: "flex", flexDirection: "column", alignItems: "center" }}>
      <Box sx={{ position: "relative", width: size, height: size }}>
        <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={trackColor} strokeWidth={stroke} />
          <circle
            cx={size / 2} cy={size / 2} r={r} fill="none"
            stroke={color} strokeWidth={stroke} strokeLinecap="round"
            strokeDasharray={circ}
            strokeDashoffset={circ * (1 - anim / 100)}
            style={{ transition: "stroke-dashoffset 0.05s linear", filter: `drop-shadow(0 0 6px ${alpha(color, 0.6)})` }}
          />
        </svg>
        <Box sx={{
          position: "absolute", inset: 0, display: "flex", flexDirection: "column",
          alignItems: "center", justifyContent: "center", textAlign: "center",
        }}>
          <Typography variant="h6" sx={{ fontWeight: 800, lineHeight: 1, color }}>{centerTop}</Typography>
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.65rem", mt: 0.3 }}>
            {centerBottom}
          </Typography>
        </Box>
      </Box>
      <Typography variant="body2" sx={{ fontWeight: 600, mt: 1, fontSize: "0.8rem" }}>{bottomLabel}</Typography>
      {subLabel && (
        <Typography variant="caption" color="text.disabled" sx={{ fontSize: "0.65rem" }}>{subLabel}</Typography>
      )}
    </Box>
  );
}

function KPICard({ title, value, subtitle, icon, trend, color = ACCENT, loading }: {
  title: string; value: string | number; subtitle?: string;
  icon: React.ReactNode; trend?: "up" | "down"; color?: string; loading?: boolean;
}) {
  return (
    <Card sx={{ position: "relative", overflow: "hidden",
      "&::before": { content: '""', position: "absolute", top: 0, left: 0, right: 0, height: 3,
        background: `linear-gradient(90deg, ${color}, ${alpha(color, 0)})` } }}>
      <CardContent sx={{ p: 2.5 }}>
        <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", mb: 2 }}>
          <Box sx={{ width: 44, height: 44, borderRadius: 2, bgcolor: alpha(color, 0.12),
            display: "flex", alignItems: "center", justifyContent: "center", color }}>
            {icon}
          </Box>
          {trend && (
            <Chip
              icon={trend === "up" ? <TrendingUp sx={{ fontSize: "14px !important" }} /> : <TrendingDown sx={{ fontSize: "14px !important" }} />}
              label={trend === "up" ? "Up" : "Down"} size="small"
              sx={{ bgcolor: alpha(trend === "up" ? ACCENT : "#ff5252", 0.12), color: trend === "up" ? ACCENT : "#ff5252",
                fontSize: "0.65rem", height: 22, "& .MuiChip-label": { px: 0.8 } }}
            />
          )}
        </Box>
        {loading ? (
          <><Skeleton width="60%" height={36} /><Skeleton width="80%" height={20} sx={{ mt: 0.5 }} /></>
        ) : (
          <>
            <Typography variant="h4" sx={{ fontWeight: 700, lineHeight: 1, mb: 0.5 }}>{value}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ fontSize: "0.8rem" }}>{title}</Typography>
            {subtitle && <Typography variant="caption" color="text.disabled" sx={{ mt: 0.5, display: "block" }}>{subtitle}</Typography>}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export default function DashboardPage() {
  const theme = useTheme();
  const isDark = theme.palette.mode === "dark";
  const { activeFY } = useAuthStore();

  const { data, isLoading } = useQuery<DashboardData>({
    queryKey: ["dashboard", activeFY],
    queryFn: async () => (await api.get(`/reports/dashboard-summary?fy=${activeFY}`)).data,
    refetchInterval: false, // Disable global 3s default
  });

  const fyLabel = activeFY.replace("_", "-");

  const ttStyle = {
    contentStyle: {
      backgroundColor: isDark ? "#1e293b" : "#ffffff",
      border: `1px solid ${isDark ? "#334155" : "#cbd5e1"}`,
      borderRadius: 8,
      fontSize: "0.75rem",
      color: isDark ? "#f8fafc" : "#0f172a",
    },
    labelStyle: { color: isDark ? "#94a3b8" : "#64748b" },
  };

  return (
    <Box sx={{ pb: 3 }}>
      {/* ── KPI Metrics Grid ── */}
      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <KPICard
            title="Today's Vouchers"
            value={data?.today_vouchers ?? 0}
            subtitle="Entries posted today"
            icon={<ReceiptLong />}
            trend="up"
            color={isDark ? "#4ade80" : "#0f5132"}
            loading={isLoading}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <KPICard
            title="Pending Bills"
            value={`₹${((data?.pending_bills ?? 0) / 1000).toFixed(1)}K`}
            subtitle="Unpaid labour bills"
            icon={<PendingActions />}
            trend="down"
            color="#ed6c02"
            loading={isLoading}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <KPICard
            title="Pending Inward"
            value={data?.pending_inward ?? 0}
            subtitle="In-progress inward batches"
            icon={<Inventory2 />}
            color="#0288d1"
            loading={isLoading}
          />
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <KPICard
            title="Today's Production"
            value={`${(data?.today_production ?? 0).toFixed(2)} units`}
            subtitle="Stock inward received today"
            icon={<Factory />}
            trend="up"
            color="#7c4dff"
            loading={isLoading}
          />
        </Grid>
      </Grid>

      {/* ── Daily Process Flow (Inward vs Outward) ── */}
      <Grid container spacing={2.5} sx={{ mb: 3 }}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Card variant="outlined" sx={{ borderRadius: 2 }}>
            <CardContent sx={{ p: 2.5 }}>
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 3 }}>
                <Box>
                  <Typography variant="h6" sx={{ fontWeight: 700 }} color="text.primary">
                    Daily Process Flow (Inward vs Outward Qty)
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    Daily Stock Inward Quantity vs Outward Quantity
                  </Typography>
                </Box>
                <Chip
                  label={`FY ${fyLabel}`}
                  size="small"
                  sx={{
                    bgcolor: isDark ? "rgba(74, 222, 128, 0.15)" : "#f0fdf4",
                    color: isDark ? "#4ade80" : "#0f5132",
                    fontWeight: 700,
                  }}
                />
              </Box>
              {isLoading ? (
                <Skeleton variant="rectangular" height={270} sx={{ borderRadius: 2 }} />
              ) : (
                <ResponsiveContainer width="100%" height={270}>
                  <BarChart data={data?.process_chart || []} margin={{ top: 5, right: 10, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={isDark ? "rgba(255,255,255,0.08)" : "#e2e8f0"} />
                    <XAxis dataKey="day" tick={{ fontSize: 11, fill: isDark ? "#94a3b8" : "#64748b" }} />
                    <YAxis tick={{ fontSize: 11, fill: isDark ? "#94a3b8" : "#64748b" }} />
                    <Tooltip {...ttStyle} formatter={(v: number) => [v.toLocaleString(), ""]} />
                    <Legend wrapperStyle={{ fontSize: "0.75rem" }} />
                    <Bar dataKey="inward_qty" name="Inward Qty" fill={isDark ? "#4ade80" : "#0f5132"} radius={[4, 4, 0, 0]} maxBarSize={24} />
                    <Bar dataKey="outward_qty" name="Outward Qty" fill={isDark ? "#38bdf8" : "#0288d1"} radius={[4, 4, 0, 0]} maxBarSize={24} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </CardContent>
          </Card>
        </Grid>

        <Grid size={{ xs: 12, lg: 4 }}>
          <Card variant="outlined" sx={{ height: "100%", borderRadius: 2 }}>
            <CardContent sx={{ p: 2.5, display: "flex", flexDirection: "column", height: "100%" }}>
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "center", mb: 1 }}>
                <Box>
                  <Typography variant="h6" sx={{ fontWeight: 700 }}>
                    Performance Rings
                  </Typography>
                  <Typography variant="body2" color="text.secondary">
                    FY {fyLabel} totals
                  </Typography>
                </Box>
                <Chip
                  label={`FY ${fyLabel}`}
                  size="small"
                  sx={{
                    bgcolor: isDark ? "rgba(74, 222, 128, 0.15)" : "#f0fdf4",
                    color: isDark ? "#4ade80" : "#0f5132",
                    fontWeight: 700,
                  }}
                />
              </Box>
              {isLoading ? (
                <Skeleton variant="rectangular" height={280} sx={{ borderRadius: 2 }} />
              ) : (
                <Box sx={{
                  display: "flex", flexWrap: "wrap", justifyContent: "space-around",
                  alignItems: "center", flex: 1, gap: 1, py: 1,
                }}>
                  <RingChart
                    size={128}
                    pct={data && (data.total_inward_weight + data.total_outward_weight) > 0
                      ? (data.total_inward_weight / (data.total_inward_weight + data.total_outward_weight)) * 100
                      : 0}
                    color={isDark ? "#4ade80" : "#0f5132"}
                    trackColor={isDark ? "rgba(56, 189, 248, 0.25)" : "rgba(2, 136, 209, 0.18)"}
                    centerTop={`${data && (data.total_inward_weight + data.total_outward_weight) > 0
                      ? Math.round((data.total_inward_weight / (data.total_inward_weight + data.total_outward_weight)) * 100)
                      : 0}%`}
                    centerBottom="Inward share"
                    bottomLabel="Weight Flow"
                    subLabel={`In ${formatWeight(data?.total_inward_weight ?? 0)} / Out ${formatWeight(data?.total_outward_weight ?? 0)} kg`}
                  />
                  <RingChart
                    size={128}
                    pct={data && data.total_invoiced > 0 ? (data.total_collected / data.total_invoiced) * 100 : 0}
                    color="#7c4dff"
                    trackColor={isDark ? "rgba(237, 108, 2, 0.25)" : "rgba(237, 108, 2, 0.18)"}
                    centerTop={`${data && data.total_invoiced > 0 ? Math.round((data.total_collected / data.total_invoiced) * 100) : 0}%`}
                    centerBottom="Collected"
                    bottomLabel="Invoice vs Payment"
                    subLabel={`₹${formatAmount(data?.total_collected ?? 0)} of ₹${formatAmount(data?.total_invoiced ?? 0)}`}
                  />
                </Box>
              )}
            </CardContent>
          </Card>
        </Grid>
      </Grid>

      {/* ── Quick Navigation Shortcuts ── */}
      <Card variant="outlined" sx={{ borderRadius: 2 }}>
        <CardContent sx={{ p: 2.5 }}>
          <Typography variant="h6" sx={{ fontWeight: 700, mb: 2 }}>
            Quick Operations
          </Typography>
          <Grid container spacing={2}>
            {[
              { label: "Inward Voucher", path: "/process-voucher/inward", color: isDark ? "#4ade80" : "#0f5132" },
              { label: "Outward Voucher", path: "/process-voucher/outward", color: isDark ? "#38bdf8" : "#0288d1" },
              { label: "Labour Bill", path: "/labour-bill", color: "#ed6c02" },
              { label: "Payment Voucher", path: "/vouchers/payment", color: "#7c4dff" },
              { label: "Receipt Voucher", path: "/vouchers/receipt", color: "#2e7d32" },
              { label: "Stock in Hand", path: "/reports/stock-in-hand", color: "#1976d2" },
              { label: "Day Book", path: "/reports/day-book", color: "#d32f2f" },
              { label: "Pending Bills", path: "/reports/pending-bills", color: "#ed6c02" },
            ].map((item) => (
              <Grid size={{ xs: 6, sm: 4, md: 3, lg: 1.5 }} key={item.label}>
                <Box
                  component="a"
                  href={item.path}
                  sx={{
                    display: "flex",
                    flexDirection: "column",
                    alignItems: "center",
                    p: 2,
                    borderRadius: 2,
                    border: "1px solid",
                    borderColor: "divider",
                    bgcolor: "background.paper",
                    textAlign: "center",
                    textDecoration: "none",
                    cursor: "pointer",
                    transition: "all 0.2s ease-in-out",
                    "&:hover": {
                      borderColor: item.color,
                      bgcolor: alpha(item.color, isDark ? 0.12 : 0.04),
                      transform: "translateY(-3px)",
                      boxShadow: `0 4px 12px ${alpha(item.color, isDark ? 0.3 : 0.15)}`,
                    },
                  }}
                >
                  <Box sx={{ width: 10, height: 10, borderRadius: "50%", bgcolor: item.color, mb: 1 }} />
                  <Typography variant="body2" sx={{ fontSize: "0.8rem", fontWeight: 600, color: "text.primary" }}>
                    {item.label}
                  </Typography>
                </Box>
              </Grid>
            ))}
          </Grid>
        </CardContent>
      </Card>
    </Box>
  );
}
