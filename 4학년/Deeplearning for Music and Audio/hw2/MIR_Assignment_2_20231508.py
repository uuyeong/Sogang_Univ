
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Union, Callable

import torch
import torch.nn as nn
import torchaudio
from torch.utils.data import DataLoader
from tqdm import tqdm
import pandas as pd
import matplotlib.pyplot as plt
import IPython.display as ipd

from MIR_Assignment_2_predefined import MTATDataset, SpecModel, AudioModel, get_roc_auc, get_tpr_fpr

class OnTheFlyDataset(MTATDataset):
  def __init__(self, dir_path:str, split:str='train', num_max_data:int=4000, sr:int=16000):
    super().__init__(dir_path, split, num_max_data, sr)
    
  def __getitem__(self, idx):
    mp3_path = self.labels['mp3_path'].iloc[idx]
    audio, sr = torchaudio.load(self.dir / mp3_path)
    audio = torchaudio.functional.resample(audio, sr, self.sr)
    audio = audio.mean(dim=0)
    label = self.label_tensor[idx].float()
    return audio, label
  
class PreProcessDataset(MTATDataset):
  def __init__(self, dir_path:str, split:str='train', num_max_data:int=4000, sr:int=16000):
    super().__init__(dir_path, split, num_max_data, sr)
    
    self.pre_process_and_save_data()
    
  def pre_process_and_save_data(self):
    for idx, mp3_path in enumerate(self.labels['mp3_path'].values):
      pt_path = self.dir / Path(mp3_path).with_suffix('.pt')
      if not pt_path.exists():
        audio, sr = torchaudio.load(self.dir / mp3_path)
        audio = torchaudio.functional.resample(audio, sr, self.sr)
        audio = audio.mean(dim=0)
        label = self.label_tensor[idx].float()
        torch.save({'audio': audio, 'label': label}, pt_path)

    
    
  def __getitem__(self, idx):
    mp3_path = self.labels['mp3_path'].iloc[idx]
    pt_path = self.dir / Path(mp3_path).with_suffix('.pt')
    data = torch.load(pt_path, weights_only=False)
    audio_sample = data['audio']
    label = data['label']
    return audio_sample, label


class OnMemoryDataset(MTATDataset):
  def __init__(self, dir_path:str, split:str='train', num_max_data:int=4000, sr:int=16000):
    super().__init__(dir_path, split, num_max_data, sr)
    
    self.loaded_audios = self.load_audio()
    
  def load_audio(self):
    total_audio_datas = []
    for mp3_path in self.labels['mp3_path'].values:
      audio, sr = torchaudio.load(self.dir / mp3_path)
      audio = torchaudio.functional.resample(audio, sr, self.sr)
      audio = audio.mean(dim=0)
      total_audio_datas.append(audio)
    return total_audio_datas

  def __getitem__(self, idx):
    audio_sample = self.loaded_audios[idx]
    label = self.label_tensor[idx].float()
    return audio_sample, label
  

class YourModel(AudioModel):
  # Cautions: You have to define default values for all the parameters
  def __init__(self, sr=16000, n_fft=1024, hop_length=512, n_mels=96, hidden_size=64, num_output=50):
    super().__init__(sr, n_fft, hop_length, n_mels, hidden_size, num_output)
    
    # TODO: Implement your own model
    self.conv_layer = nn.Sequential(
      nn.Conv2d(1, hidden_size, kernel_size=3, padding=1),
      nn.BatchNorm2d(hidden_size),
      nn.ReLU(),
      nn.MaxPool2d((2, 4)),
      nn.Conv2d(hidden_size, hidden_size * 2, kernel_size=3, padding=1),
      nn.BatchNorm2d(hidden_size * 2),
      nn.ReLU(),
      nn.MaxPool2d((2, 4)),
      nn.Conv2d(hidden_size * 2, hidden_size * 4, kernel_size=3, padding=1),
      nn.BatchNorm2d(hidden_size * 4),
      nn.ReLU(),
      nn.AdaptiveMaxPool2d((1, 1)),
    )
    self.final_layer = nn.Linear(hidden_size * 4, num_output)

    
  
  def forward(self, x):
    # TODO: Implement your own forward pass
    spec = self.get_spec(x)           # (batch, n_mels, time)
    spec = spec.unsqueeze(1)          # (batch, 1, n_mels, time) — 채널 차원 추가
    out = self.conv_layer(spec)       # (batch, hidden_size*4, 1, 1)
    out = out.view(out.size(0), -1)   # (batch, hidden_size*4)
    out = self.final_layer(out)
    return torch.sigmoid(out)
  
  
def get_conv1d_output_with_linear(atensor, conv1d_linear, kernel_size):
  
  batch_size, in_channels, sequence_length = atensor.shape  
  # TODO: Implement the forward pass
  # Assume stride=1 and padding=0 for simplicity
  # To match with the result of nn.Conv1d, flatten the input tensor without changing dimension order
  
  batch_size, in_channels, sequence_length = atensor.shape
  output_length = sequence_length - kernel_size + 1

  outputs = []
  for t in range(output_length):
    window = atensor[:, :, t:t + kernel_size]
    window_flat = window.reshape(batch_size, -1)
    outputs.append(conv1d_linear(window_flat))

  return torch.stack(outputs, dim=-1)



def get_conv2d_output_with_linear(atensor, conv2d_linear, kernel_size):
  
  batch_size, in_channels, height, width = atensor.shape
  output_height = height - kernel_size + 1
  output_width  = width  - kernel_size + 1

  rows = []
  for h in range(output_height):
    cols = []
    for w in range(output_width):
      window = atensor[:, :, h:h + kernel_size, w:w + kernel_size]
      window_flat = window.reshape(batch_size, -1)
      cols.append(conv2d_linear(window_flat))
    rows.append(torch.stack(cols, dim=-1))
  
  return torch.stack(rows, dim=-2)



def get_binary_cross_entropy(pred:torch.Tensor, target:torch.Tensor, eps=1e-8):
  loss = -(target * torch.log(pred + eps) + (1 - target) * torch.log(1 - pred + eps))
  return loss.mean()



def get_precision_and_recall(pred:torch.Tensor, target:torch.Tensor, threshold:float):
  thresh_pred = pred > threshold

  tp               = torch.sum((thresh_pred == 1) & (target == 1)).float()
  total_pos_pred   = torch.sum(thresh_pred == 1).float()
  total_pos_gt     = torch.sum(target == 1).float()

  precision = tp / total_pos_pred if total_pos_pred > 0 else torch.tensor(1.0)
  recall    = tp / total_pos_gt   if total_pos_gt   > 0 else torch.tensor(1.0)

  assert not (torch.isnan(precision) or torch.isnan(recall))
  return precision, recall
  

def get_precision_recall_auc(pred:torch.Tensor, target:torch.Tensor, num_grid=500):
  auc = 0
  prev_recall = 0
  for thresh in reversed(torch.linspace(0, 1, num_grid)):
    precision, recall = get_precision_and_recall(pred, target, threshold=thresh)
    auc += precision * (recall - prev_recall)
    prev_recall = recall
  return auc



def draw_pr_auc_curve(pred:torch.Tensor, target:torch.Tensor, num_grid=500):
  '''
  This function draws PR curve for given prediction and target.
  Assume pred.shape == target.shape
  
  pred (torch.Tensor): predicted value of a neural network model for a given input 
  target (torch.Tensor): ground-truth label for a given input, given in multi-hot encoding
  '''
  pr_curve = []
  for thresh in reversed(torch.linspace(0,1,num_grid)):
    precision, recall = get_precision_and_recall(pred, target, threshold=thresh)
    pr_curve.append((recall, precision))
    
  pr_curve = torch.tensor(pr_curve)
  return pr_curve


def get_f1_score(pred:torch.Tensor, target:torch.Tensor, threshold:float):
  precision, recall = get_precision_and_recall(pred, target, threshold)
  denom = precision + recall
  if denom == 0:
    return torch.tensor(0.0)
  return 2 * precision * recall / denom


def find_best_threshold_for_each_class(pred:torch.Tensor, target:torch.Tensor, num_grid=100):
  num_classes = pred.shape[1]
  best_thresholds = torch.zeros(num_classes)

  for c in range(num_classes):
    best_f1 = -1.0
    best_thresh = 0.5
    for thresh in torch.linspace(0, 1, num_grid):
      f1 = get_f1_score(pred[:, c], target[:, c], thresh.item())
      if f1.item() > best_f1:
        best_f1 = f1.item()
        best_thresh = thresh.item()
    best_thresholds[c] = best_thresh

  return best_thresholds


def get_f1_score_for_each_class(pred, target, best_thresholds):
  num_classes = pred.shape[1]
  f1_scores = torch.zeros(num_classes)
  for c in range(num_classes):
    f1_scores[c] = get_f1_score(pred[:, c], target[:, c], best_thresholds[c].item())
  return f1_scores


def collect_every_pred_and_label(model:nn.Module, data_loader:DataLoader, device='cuda'):
  model.eval()
  model.to(device)
  all_preds  = []
  all_labels = []
  with torch.no_grad():
    for batch in data_loader:
      audio, label = batch
      pred = model(audio.to(device))
      all_preds.append(pred.cpu())
      all_labels.append(label.cpu())
  every_pred  = torch.cat(all_preds,  dim=0)
  every_label = torch.cat(all_labels, dim=0)
  return every_pred, every_label



def get_audio_prediction(audio_path:str, model:nn.Module, best_thresholds:torch.Tensor, target_sr=16000):
  audio, sr = torchaudio.load(audio_path)
  audio = torchaudio.functional.resample(audio, sr, target_sr)
  audio = audio.mean(dim=0)

  device = next(model.parameters()).device
  with torch.no_grad():
    pred = model(audio.unsqueeze(0).to(device))
  pred = pred.squeeze(0).cpu()

  mask = pred > best_thresholds.cpu()
  predicted_tags = [model.vocab[i] for i in range(len(mask)) if mask[i]]

  return audio, predicted_tags



if __name__ == '__main__':
  data_dir = Path('MTAT_SMALL/')

  your_model = YourModel(n_mels=48, hidden_size=32)
  ckpt = torch.load('your_model_best.pt', weights_only=False)
  weight = ckpt['weight'] if 'weight' in ckpt else ckpt
  your_model.load_state_dict(weight)
  your_model.vocab = ckpt['vocab'] if 'vocab' in ckpt else OnTheFlyDataset(data_dir).vocab
  print(f"Model Loaded")
  
  in_channels = 10
  out_channels = 2
  kernel_size = 4

  dummy_input = torch.randn(5, in_channels, 23)

  conv1d = nn.Conv1d(in_channels=in_channels, out_channels=out_channels, kernel_size=kernel_size, stride=1, padding=0)
  output = conv1d(dummy_input)
  print(output.shape)

  conv1d_linear = nn.Linear(in_channels * kernel_size, out_channels)
  conv1d_linear.weight.data = conv1d.weight.data.view(out_channels, -1).clone()
  conv1d_linear.bias.data = conv1d.bias.data.clone()


  linear_output = get_conv1d_output_with_linear(dummy_input, conv1d_linear, kernel_size)
  assert linear_output.shape == output.shape, "Output tensors have different shapes"
  assert torch.allclose(output, linear_output, atol=1e-6), "Output tensors are different"
  
  in_channels = 10
  out_channels = 2
  kernel_size = 4


  dummy_input = torch.randn(5, in_channels, 13, 17)

  conv2d = nn.Conv2d(in_channels=in_channels, out_channels=out_channels, kernel_size=kernel_size, stride=1, padding=0)
  output = conv2d(dummy_input)

  conv2d_linear = nn.Linear(in_channels * kernel_size * kernel_size, out_channels)
  conv2d_linear.weight.data = conv2d.weight.data.view(out_channels, -1).clone()
  conv2d_linear.bias.data = conv2d.bias.data.clone()



  linear_output = get_conv2d_output_with_linear(dummy_input, conv2d_linear, kernel_size)
  assert linear_output.shape == output.shape, "Output tensors have different shapes"
  assert torch.allclose(output, linear_output, atol=1e-6), "Output tensors are different"


  pre_calculated_data = torch.load('assignment2_data.pt')
  pre_cal_test_pred = pre_calculated_data['test_pred']
  pre_cal_test_label = pre_calculated_data['test_label']
  
  best_thresholds = find_best_threshold_for_each_class(pre_cal_test_pred, pre_cal_test_label, num_grid=100)

  your_audio_path = data_dir / '2/zephyrus-angelus-11-ave_maria__virgo_serena_josquin_des_prez-0-29.mp3'
  your_model.to('cpu')
  your_model.eval()
  y, pred = get_audio_prediction(your_audio_path, your_model, best_thresholds)

  print(f"pred: {pred}")
  
