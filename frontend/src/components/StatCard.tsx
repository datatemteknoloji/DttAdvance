import React from 'react';
import { Paper, Typography, Box, Tooltip } from '@mui/material';

interface StatCardProps {
  title: string;
  value: number;
  tooltip?: string;
}

const StatCard: React.FC<StatCardProps> = ({ title, value, tooltip }) => {
  // Tooltip içeriğini useMemo ile memoize et
  const tooltipContent = React.useMemo(() => {
    if (!tooltip) return null;
    return (
      <Box component="div" sx={{ whiteSpace: 'pre-line' }}>
        {tooltip}
      </Box>
    );
  }, [tooltip]);

  const cardContent = (
    <Paper sx={{ p: 3, textAlign: 'center' }}>
      <Typography variant="h4" component="div">
        {value}
      </Typography>
      <Typography variant="body2" color="text.secondary">
        {title}
      </Typography>
    </Paper>
  );

  if (tooltip && tooltipContent) {
    return (
      <Tooltip 
        title={tooltipContent}
        arrow 
        placement="top"
        enterDelay={300}
        leaveDelay={200}
        disableInteractive={false}
        PopperProps={{
          modifiers: [
            {
              name: 'offset',
              options: {
                offset: [0, 8],
              },
            },
          ],
        }}
      >
        {cardContent}
      </Tooltip>
    );
  }

  return cardContent;
};

export default React.memo(StatCard, (prevProps, nextProps) => {
  // Custom comparison function - sadece değerler değiştiğinde re-render
  return (
    prevProps.title === nextProps.title &&
    prevProps.value === nextProps.value &&
    prevProps.tooltip === nextProps.tooltip
  );
});

