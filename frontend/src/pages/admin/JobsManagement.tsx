import React, { useEffect, useState } from 'react';
import {
  Box,
  Typography,
  Button,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField,
  Chip,
  Alert,
  CircularProgress,
  FormControl,
  InputLabel,
  Select,
  MenuItem,
} from '@mui/material';
import { 
  PlayArrow as PlayIcon,
  Refresh as RefreshIcon,
} from '@mui/icons-material';
import api from '../../services/api';

interface Job {
  id: number;
  name: string;
  description: string | null;
  job_type: string;
  script_id: number | null;
  schedule_cron: string | null;
  is_active: boolean;
  last_run_at: string | null;
  last_run_status: string | null;
  config: any;
  created_at: string;
}

const JobsManagement: React.FC = () => {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loading, setLoading] = useState(false);
  const [runDialogOpen, setRunDialogOpen] = useState(false);
  const [selectedJob, setSelectedJob] = useState<Job | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    fetchJobs();
  }, []);

  const fetchJobs = async () => {
    setLoading(true);
    try {
      const response = await api.get('/jobs/jobs');
      setJobs(response.data);
    } catch (error) {
      console.error('Jobs fetch failed:', error);
    } finally {
      setLoading(false);
    }
  };

  const handleRunJob = async () => {
    if (!selectedJob) return;

    setRunning(true);
    try {
      const response = await api.post(`/jobs/jobs/${selectedJob.id}/run`, {
        job_id: selectedJob.id,
        target_vms: null, // All applicable VMs
      });

      alert(`Job başlatıldı! ${response.data.message}\n\nExecution ID: ${response.data.execution_id || 'N/A'}`);
      setRunDialogOpen(false);
      setSelectedJob(null);
      fetchJobs();
    } catch (error: any) {
      console.error('Job run failed:', error);
      alert('Job çalıştırılamadı: ' + (error.response?.data?.detail || 'Bilinmeyen hata'));
    } finally {
      setRunning(false);
    }
  };

  const getJobTypeLabel = (jobType: string) => {
    switch (jobType) {
      case 'high_cpu_memory_report':
        return 'Yüksek CPU/Memory Raporu';
      case 'custom':
        return 'Özel Job';
      default:
        return jobType;
    }
  };

  const getStatusColor = (status: string | null) => {
    if (!status) return 'default';
    switch (status) {
      case 'success':
        return 'success';
      case 'failed':
        return 'error';
      case 'running':
        return 'info';
      default:
        return 'default';
    }
  };

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 2 }}>
        <Typography variant="h4">Planlı Görevler (Jobs)</Typography>
        <Button
          variant="outlined"
          startIcon={<RefreshIcon />}
          onClick={fetchJobs}
          disabled={loading}
        >
          Yenile
        </Button>
      </Box>

      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', p: 3 }}>
          <CircularProgress />
        </Box>
      ) : (
        <TableContainer component={Paper}>
          <Table>
            <TableHead>
              <TableRow>
                <TableCell>Ad</TableCell>
                <TableCell>Açıklama</TableCell>
                <TableCell>Tip</TableCell>
                <TableCell>Durum</TableCell>
                <TableCell>Son Çalıştırma</TableCell>
                <TableCell>Son Durum</TableCell>
                <TableCell>İşlemler</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {jobs.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={7} align="center">
                    Henüz job tanımlanmamış
                  </TableCell>
                </TableRow>
              ) : (
                jobs.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell>{job.name}</TableCell>
                    <TableCell>{job.description || '-'}</TableCell>
                    <TableCell>{getJobTypeLabel(job.job_type)}</TableCell>
                    <TableCell>
                      <Chip 
                        label={job.is_active ? 'Aktif' : 'Pasif'} 
                        color={job.is_active ? 'success' : 'default'}
                        size="small"
                      />
                    </TableCell>
                    <TableCell>
                      {job.last_run_at 
                        ? new Date(job.last_run_at).toLocaleString('tr-TR')
                        : '-'}
                    </TableCell>
                    <TableCell>
                      {job.last_run_status ? (
                        <Chip 
                          label={job.last_run_status} 
                          color={getStatusColor(job.last_run_status) as any}
                          size="small"
                        />
                      ) : (
                        '-'
                      )}
                    </TableCell>
                    <TableCell>
                      <Button
                        size="small"
                        startIcon={<PlayIcon />}
                        onClick={() => {
                          setSelectedJob(job);
                          setRunDialogOpen(true);
                        }}
                        disabled={!job.is_active}
                      >
                        Çalıştır
                      </Button>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      {/* Run Job Dialog */}
      <Dialog 
        open={runDialogOpen} 
        onClose={() => {
          setRunDialogOpen(false);
          setSelectedJob(null);
        }} 
        maxWidth="sm" 
        fullWidth
      >
        <DialogTitle>
          Job Çalıştır: {selectedJob?.name}
        </DialogTitle>
        <DialogContent>
          {selectedJob && (
            <>
              <Alert severity="info" sx={{ mb: 2 }}>
                Bu job tüm uygun VM'lerde çalıştırılacak. Devam etmek istiyor musunuz?
              </Alert>
              <Typography variant="body2" color="text.secondary">
                <strong>Tip:</strong> {getJobTypeLabel(selectedJob.job_type)}
              </Typography>
              {selectedJob.description && (
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                  <strong>Açıklama:</strong> {selectedJob.description}
                </Typography>
              )}
            </>
          )}
        </DialogContent>
        <DialogActions>
          <Button 
            onClick={() => {
              setRunDialogOpen(false);
              setSelectedJob(null);
            }}
            disabled={running}
          >
            İptal
          </Button>
          <Button 
            onClick={handleRunJob} 
            variant="contained"
            disabled={running}
            startIcon={running ? <CircularProgress size={16} /> : <PlayIcon />}
          >
            {running ? 'Çalıştırılıyor...' : 'Çalıştır'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
};

export default JobsManagement;








