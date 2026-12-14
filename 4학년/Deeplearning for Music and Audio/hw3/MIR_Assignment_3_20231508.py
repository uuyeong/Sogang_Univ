import torch
import torch.nn as nn
import muspy
from torch.utils.data import DataLoader
from torch.nn.utils.rnn import pad_sequence, pack_sequence, PackedSequence, pad_packed_sequence, pack_padded_sequence
from tqdm.auto import tqdm

def rnn_single_step(current_input:torch.Tensor, prev_hidden:torch.Tensor, hh_weight:torch.Tensor, ih_weight:torch.Tensor, bias:torch.Tensor) -> torch.Tensor:
  # h_t = tanh(W * x_t + U * h_{t-1} + b)
  return torch.tanh(ih_weight @ current_input + hh_weight @ prev_hidden + bias)


def initialize_hidden_state_for_single_batch(hidden_dim:int) -> torch.Tensor:
  return torch.zeros(hidden_dim)


def rnn_for_entire_timestep(input_seq:torch.Tensor, prev_hidden:torch.Tensor, hh_weight:torch.Tensor, ih_weight:torch.Tensor, bias:torch.Tensor) -> tuple:
  outputs = []
  hidden = prev_hidden
  for t in range(input_seq.shape[0]):
    hidden = rnn_single_step(input_seq[t], hidden, hh_weight, ih_weight, bias)
    outputs.append(hidden)
  output = torch.stack(outputs, dim=0)
  return output, hidden

class CustomEmbeddingLayer(nn.Module):
  def __init__(self, num_embeddings, embedding_dim):
    super().__init__()
    self.weight = torch.randn(num_embeddings, embedding_dim)
    
  def forward(self, x:torch.LongTensor):
    return self.weight[x]
  
class MelodyDataset:
  def __init__(self, muspy_dataset, vocabs=None):
    '''
    The dataset takes vocabs as an argument. If vocabs is None, the dataset will automatically generate vocabs from the given dataset.
    This is useful when you want to use the same vocabs for training and test dataset.
    
    '''
    self.dataset = muspy_dataset
    
    if vocabs is None:
      '''
      Even though you don't have to add 'pad' when if you only use PackedSequence, we will add 'pad' to the vocabulary just in case using paddings.
      '''
      self.idx2pitch, self.idx2dur = self._get_vocab_info()
      self.idx2pitch = ['pad', 'start', 'end'] + self.idx2pitch 
      self.idx2dur = ['pad', 'start', 'end'] + self.idx2dur
      self.pitch2idx = {x:i for i, x in enumerate(self.idx2pitch)}
      self.dur2idx = {x:i for i, x in enumerate(self.idx2dur)}
      
    else:
      self.idx2pitch, self.idx2dur, self.pitch2idx, self.dur2idx = vocabs
    
  def _get_vocab_info(self):
    entire_pitch = []
    entire_dur = []
    for note_rep in self.dataset:
      pitch_in_piece = note_rep[:, 1]
      dur_in_piece = note_rep[:, 2]
      entire_pitch += pitch_in_piece.tolist()
      entire_dur += dur_in_piece.tolist()
    return list(set(entire_pitch)), list(set(entire_dur))
  
  def get_vocabs(self):
    return self.idx2pitch, self.idx2dur, self.pitch2idx, self.dur2idx
    
  def __len__(self):
    return len(self.dataset)
  
  def __getitem__(self, idx):
    note_rep = self.dataset[idx]    
    pitches    = note_rep[:, 1].tolist()
    durations  = note_rep[:, 2].tolist()

    pitch_idxs = [self.pitch2idx[p] for p in pitches]
    dur_idxs   = [self.dur2idx[d]   for d in durations]

    start_p, start_d = self.pitch2idx['start'], self.dur2idx['start']
    end_p,   end_d   = self.pitch2idx['end'],   self.dur2idx['end']

    melody = torch.LongTensor(
        [[start_p, start_d]] + list(zip(pitch_idxs, dur_idxs))
    )
    shifted_melody = torch.LongTensor(
        list(zip(pitch_idxs, dur_idxs)) + [[end_p, end_d]]
    )
    return melody, shifted_melody

def pack_collate(raw_batch:list):
  melodies        = [item[0] for item in raw_batch]
  shifted_melodies = [item[1] for item in raw_batch]
  packed_melody         = pack_sequence(melodies,         enforce_sorted=False)
  packed_shifted_melody = pack_sequence(shifted_melodies, enforce_sorted=False)
  return packed_melody, packed_shifted_melody


class MelodyLanguageModel(nn.Module):
  def __init__(self, hidden_size, embed_size, vocabs):
    super().__init__()
    
    self.idx2pitch, self.idx2dur, self.pitch2idx, self.dur2idx = vocabs
    self.hidden_size = hidden_size
    self.embed_size = embed_size
    self.num_pitch = len(self.idx2pitch)
    self.num_dur = len(self.idx2dur)
    self.num_layers = 3
    
    self.pitch_embedder = nn.Embedding(self.num_pitch, embed_size)
    self.dur_embedder   = nn.Embedding(self.num_dur,   embed_size)
    self.rnn = nn.GRU(embed_size * 2, hidden_size, num_layers=self.num_layers, batch_first=True)
    self.final_layer = nn.Linear(hidden_size, self.num_pitch + self.num_dur)
    
  def get_concat_embedding(self, input_seq):
    pitch_emb = self.pitch_embedder(input_seq[..., 0])
    dur_emb   = self.dur_embedder(input_seq[..., 1])
    return torch.cat([pitch_emb, dur_emb], dim=-1)
  
  
  def initialize_rnn(self, batch_size: int) -> torch.Tensor :
    return torch.zeros([self.num_layers, batch_size, self.hidden_size])

  
  def forward(self, input_seq:torch.LongTensor):
    device = next(self.parameters()).device

    if isinstance(input_seq, torch.Tensor):
      concat_emb  = self.get_concat_embedding(input_seq)
      init_hidden = self.initialize_rnn(input_seq.shape[0]).to(device)
      rnn_out, _  = self.rnn(concat_emb, init_hidden)
      logits      = self.final_layer(rnn_out)
      pitch_dist  = torch.softmax(logits[..., :self.num_pitch], dim=-1)
      dur_dist    = torch.softmax(logits[..., self.num_pitch:],  dim=-1)
      return pitch_dist, dur_dist

    elif isinstance(input_seq, PackedSequence):
      # PackedSequence.data에 임베딩 적용 후 새 PackedSequence 생성
      emb_data   = self.get_concat_embedding(input_seq.data)
      packed_emb = PackedSequence(emb_data, input_seq.batch_sizes,
                                  input_seq.sorted_indices, input_seq.unsorted_indices)

      batch_size  = input_seq.batch_sizes[0].item()
      init_hidden = self.initialize_rnn(batch_size).to(device)
      rnn_out, _  = self.rnn(packed_emb, init_hidden)

      logits     = self.final_layer(rnn_out.data)
      pitch_dist = PackedSequence(torch.softmax(logits[:, :self.num_pitch], dim=-1),
                                  rnn_out.batch_sizes, rnn_out.sorted_indices, rnn_out.unsorted_indices)
      dur_dist   = PackedSequence(torch.softmax(logits[:, self.num_pitch:],  dim=-1),
                                  rnn_out.batch_sizes, rnn_out.sorted_indices, rnn_out.unsorted_indices)
      return pitch_dist, dur_dist


def get_nll_loss(prob_distribution, correct_class):
  assert prob_distribution.dim() == 2 and correct_class.dim() == 1, "Let's assume we only take 2D tensor for prob_distribution and 1D tensor for correct_class"
  correct_prob = prob_distribution[torch.arange(len(correct_class)), correct_class]
  return -torch.log(correct_prob)


def get_loss_for_single_batch(model, batch, device):
  melody, shifted_melody = batch
  melody = melody.to(device)
  shifted_melody = shifted_melody.to(device)

  pitch_out, dur_out = model(melody)

  # PackedSequence일 경우 .data로 직접 접근
  if isinstance(pitch_out, PackedSequence):
    pitch_loss = get_nll_loss(pitch_out.data, shifted_melody.data[:, 0])
    dur_loss   = get_nll_loss(dur_out.data,   shifted_melody.data[:, 1])
  else:
    # Tensor일 경우 reshape 후 처리
    B, T, _ = shifted_melody.shape
    pitch_loss = get_nll_loss(pitch_out.view(B * T, -1), shifted_melody.view(B * T, 2)[:, 0])
    dur_loss   = get_nll_loss(dur_out.view(B * T, -1),   shifted_melody.view(B * T, 2)[:, 1])

  return (pitch_loss.mean() + dur_loss.mean()) / 2

def get_initial_input_and_hidden_state(model, batch_size=1):
  start_pitch_idx = model.pitch2idx['start']
  start_dur_idx   = model.dur2idx['start']

  initial_input_vec = torch.LongTensor([[[start_pitch_idx, start_dur_idx]]]).expand(batch_size, 1, 2).clone()
  initial_hidden = torch.zeros(model.num_layers, batch_size, model.hidden_size)

  return initial_input_vec, initial_hidden

def predict_single_step(model, cur_input, prev_hidden):
  concat_emb = model.get_concat_embedding(cur_input)
  rnn_out, last_hidden = model.rnn(concat_emb, prev_hidden)
  logits = model.final_layer(rnn_out)

  pitch_dist = torch.softmax(logits[..., :model.num_pitch], dim=-1)
  dur_dist   = torch.softmax(logits[..., model.num_pitch:],  dim=-1)

  pitch_sample = pitch_dist[0, 0].multinomial(num_samples=1, replacement=False)
  dur_sample   = dur_dist[0, 0].multinomial(num_samples=1, replacement=False)

  cur_output = torch.cat([pitch_sample, dur_sample], dim=0).view(1, 1, 2)
  return cur_output, last_hidden


def is_end_token(model, cur_output):
  pitch_idx = cur_output[0, 0, 0].item()
  dur_idx   = cur_output[0, 0, 1].item()

  pitch_token = model.idx2pitch[pitch_idx]
  dur_token   = model.idx2dur[dur_idx]

  return pitch_token in ('pad', 'start', 'end') or dur_token in ('pad', 'start', 'end')

def generate(model, random_seed=0):
  torch.manual_seed(random_seed)

  cur_input, hidden = get_initial_input_and_hidden_state(model, batch_size=1)

  generated = []
  max_length = 500  # 무한루프 방지

  while len(generated) < max_length:
    cur_output, hidden = predict_single_step(model, cur_input, hidden)
    if is_end_token(model, cur_output):
      break
    generated.append(cur_output[0, 0])
    cur_input = cur_output

  if len(generated) == 0:
    return torch.zeros(1, 2, dtype=torch.long)

  return torch.stack(generated, dim=0)



def convert_idx_pred_to_origin(pred:torch.Tensor, idx2pitch:list, idx2dur:list):
  pitch_indices = pred[:, 0].tolist()
  dur_indices   = pred[:, 1].tolist()

  pitches = [idx2pitch[i] for i in pitch_indices]
  durs    = [idx2dur[i]   for i in dur_indices]

  return torch.tensor(list(zip(pitches, durs)), dtype=torch.long)


def convert_pitch_dur_to_note_representation(pitch_dur:torch.LongTensor):
  pitches   = pitch_dur[:, 0]
  durations = pitch_dur[:, 1]
  import numpy as np # 추가 

  start_timesteps = torch.zeros(len(pitches), dtype=torch.long)
  if len(pitches) > 1:
    start_timesteps[1:] = torch.cumsum(durations[:-1], dim=0)

  velocities = torch.full((len(pitches),), 64, dtype=torch.long)

  note_repr = torch.stack([start_timesteps, pitches, durations, velocities], dim=1)
  return note_repr.numpy().astype(np.int64)



def main():
  example_input_size = 3
  example_hidden_size = 6
  example_sequence_length = 20

  torch.manual_seed(0)
  example_weight_for_hidden_to_hidden = torch.randn([example_hidden_size, example_hidden_size])
  example_weight_for_input_to_hidden = torch.randn([example_hidden_size, example_input_size])
  example_bias = torch.randn([example_hidden_size])
  example_input_sequence = torch.randn([example_sequence_length, example_input_size])

  initial_hidden = initialize_hidden_state_for_single_batch(example_hidden_size)
  assert initial_hidden.shape == torch.Size([example_hidden_size])

  single_output = rnn_single_step(example_input_sequence[0], initial_hidden, example_weight_for_hidden_to_hidden, example_weight_for_input_to_hidden, example_bias)
  assert torch.allclose(single_output, torch.Tensor([ 0.2690, -0.9982,  0.9929, -0.9535,  1.0000,  0.0081]), atol=1e-4), 'Your output is not correct. Please check your code.'

  total_output = rnn_for_entire_timestep(example_input_sequence, initial_hidden, example_weight_for_hidden_to_hidden, example_weight_for_input_to_hidden, example_bias)

  assert isinstance(total_output, tuple) and len(total_output)==2, "RNN's output has to be tuple of two tensors"
  assert isinstance(total_output[0], torch.Tensor), 'Hidden states has to be a tensor'
  assert torch.allclose(total_output[0][6], torch.tensor([ 0.8273,  0.5121, -0.5701, -0.9566,  0.9984,  0.5125]), atol= 1e-4), f"Output value is different: {total_output[0][6]}"
  assert torch.allclose(total_output[1], torch.tensor([-0.2121, -0.9892, -0.9953,  0.7993,  1.0000, -0.9995]), atol=1e-4), f"Output value is different: {total_output[1]}"

  custom_embedding_layer = CustomEmbeddingLayer(10, example_input_size)
  random_categorical_input = torch.randint(0,10, [3, 2, 2])
  random_categorical_input, custom_embedding_layer(random_categorical_input)

  your_path = 'essen_folk/'
  essen = muspy.EssenFolkSongDatabase(your_path, download_and_extract=True)
  essen.convert()

  essen_entire = essen.to_pytorch_dataset(representation='note')
  essen_split = essen.to_pytorch_dataset(representation='note', splits=(0.8, 0.1, 0.1), random_state=0)
  entire_set = MelodyDataset(essen_entire)

  train_set = MelodyDataset(essen_split['train'], vocabs=entire_set.get_vocabs())
  valid_set = MelodyDataset(essen_split['validation'], vocabs=entire_set.get_vocabs())
  test_set = MelodyDataset(essen_split['test'], vocabs=entire_set.get_vocabs())

  assert len(train_set[0]) == 2, "You have to return two variables at __getitem__"
  assert train_set[0][0].shape == train_set[0][1].shape, "Shape of Melody and Shifted melody has to be the same"

  assert (train_set[0][0][0] == torch.LongTensor([1, 1])).all(), "You have to add start token at the beginning of melody"
  assert (train_set[0][1][-1] == torch.LongTensor([2, 2])).all(), "You have to add end token at the end of melody"

  assert (train_set[0][0][-1] == torch.LongTensor([15, 29])).all(), "Last part of melody must not include the end token"
  assert (train_set[0][1][0] == torch.LongTensor([27, 19])).all(),  "First part of shifted melody must not include the start token"

  assert (train_set[20][0][1:] == train_set[20][1][:-1]).all(), "Check the melody shift"

  '''
  This cell will make error, because the length of each sample is different to each other
  '''


  hidden_size = 16
  embed_size = 20
      
  model = MelodyLanguageModel(hidden_size, embed_size, entire_set.get_vocabs())

  train_loader = DataLoader(train_set, batch_size=4, collate_fn=pack_collate, shuffle=False)
  batch = next(iter(train_loader))
  melody, shifted_melody = batch
  pitch_out, dur_out = model(melody)

  batch = next(iter(train_loader))
  melody, shifted_melody = batch
  padded_melody, _ = pad_packed_sequence(melody, batch_first=True)

  concat_embedding = model.get_concat_embedding(padded_melody)
  print(f'Your concart_embedding: \n{concat_embedding}')

  assert concat_embedding.shape[:-1] == padded_melody.shape[:-1], "Num_batch and num_timestep of concat_embedding has to be the same with input melody"
  assert concat_embedding.shape[2] == embed_size * 2, "Error in size of embedding dimension"
  assert (concat_embedding[0,0,:] == concat_embedding[1,0,:]).all(), "Error: your embedding vectors for the same input notes are different"

  single_loader = DataLoader(train_set, batch_size=1, shuffle=True)
  single_batch = next(iter(single_loader))
  single_melody, single_shifted_melody = single_batch
  pitch_out, dur_out = model(single_melody)

  assert pitch_out.shape == (1,single_melody.shape[1], model.num_pitch),  \
          f"Error in pitch_out.shape. Expected {1,single_melody.shape[1], model.num_pitch}, but got {pitch_out.shape}"
  assert dur_out.shape == (1,single_melody.shape[1], model.num_dur), \
            f"Error in dur_out.shape. Expected {1,single_melody.shape[1], model.num_dur}, but got {dur_out.shape}"

  assert (0<pitch_out).all() and (pitch_out<1).all() and (0<dur_out).all() and (dur_out<1).all(), \
            "Every output must have a value between 0 and 1 "
  assert (torch.abs(torch.sum(pitch_out, dim=-1)-1)<1e-5).all(), \
            "Sum of probability of every pitch class has to be 1"
  assert (torch.abs(torch.sum(dur_out, dim=-1)-1)<1e-5).all(), \
            "Sum of probability of every duration class has to be 1"


  train_loader = DataLoader(train_set, batch_size=5, collate_fn=pack_collate, shuffle=True)
  batch = next(iter(train_loader))
  melody, shifted_melody = batch
  pitch_out, dur_out = model(melody)

  assert isinstance(pitch_out, type(melody)) and isinstance(dur_out, type(melody)), f"Input of model was {type(melody)} but output is {type(pitch_out)}"

  assert (pitch_out.batch_sizes == melody.batch_sizes).all(), \
            "batch_sizes of input and output has to be the same"
  assert len(pitch_out.data) == len(batch[0].data), "Number of notes in input and output has to be the same"
  assert (torch.abs(torch.sum(pitch_out.data, dim=-1)-1)<1e-5).all(), \
            "Sum of probability of every pitch class has to be 1"
  assert (torch.abs(torch.sum(dur_out.data, dim=-1)-1)<1e-5).all(), \
            "Sum of probability of every duration class has to be 1"  

  torch.manual_seed(0)
  prob_distribution = torch.softmax(torch.randn([10, 3]), dim=-1)
  correct_class = torch.randint(0,3, [10])
  print(f"prob_distribution: \n{prob_distribution}, \n correct_class for each datasample: \n {correct_class.unsqueeze(1)}")

  loss = get_nll_loss(prob_distribution, correct_class)
  print('Loss: ', loss)
  assert (torch.abs(loss-torch.Tensor([1.5020, 0.7572, 0.4797, 0.7693, 0.4563, 0.8718, 0.7973, 1.3412, 1.6403, 0.2423]))<1e-4).all(), "Error in loss value"
  model.cpu()
  optimizer = torch.optim.Adam(model.parameters(), lr=0.003)
  num_iter = 20
  DEV = 'cpu'
  model.to(DEV)
  batch = next(iter(train_loader))
  for i in tqdm(range(num_iter)):
    model.train()
    loss = get_loss_for_single_batch(model, batch, device=DEV)
    loss.backward()
    optimizer.step()
    optimizer.zero_grad()

  batch_size = 2
  input_vec, initial_hidden = get_initial_input_and_hidden_state(model, batch_size=batch_size)
  print(f'input_vec: \n{input_vec} \n initial_hidden: \n {initial_hidden}')

  assert input_vec.ndim == 3
  assert initial_hidden.ndim == 3
  assert input_vec.shape == (batch_size, 1, 2)
  assert initial_hidden.shape == (model.num_layers, batch_size, model.hidden_size)

  input_vec, initial_hidden = get_initial_input_and_hidden_state(model, batch_size=1)
  out_note, last_hidden = predict_single_step(model, input_vec, initial_hidden)
  print(f'out_note: \n{out_note} \n last_hidden: \n {last_hidden}')

  assert out_note.ndim == 3
  assert last_hidden.ndim == 3
  assert out_note.shape == (1,1,2)

  assert len(set([predict_single_step(model, input_vec, initial_hidden)[0] for i in range(5)]))==5, 'Generated output has to be different based on random sampling'

  assert not is_end_token(model, torch.LongTensor([[[10, 7]]])), 'This is not end token'
  assert is_end_token(model, torch.LongTensor([[[2, 40]]])), 'This is end token'
  assert is_end_token(model, torch.LongTensor([[[25, 2]]])),  'This is end token'
  assert is_end_token(model, torch.LongTensor([[[2, 2]]])),  'This is end token'
  
  gen_out = generate(model)
  print(f"gen_out: \n {gen_out}")

  assert isinstance(gen_out, torch.LongTensor), f"output of generate() has to be torch.LongTensor, not {type(gen_out)}"
  assert gen_out.ndim == 2, f"output of generate() has to be 2D tensor, not {gen_out.ndim}D tensor"
  assert gen_out.shape[1] == 2
  
  
  converted_out = convert_idx_pred_to_origin(gen_out, model.idx2pitch, model.idx2dur)
  assert converted_out.shape == gen_out.shape
  print(f"convted_out: \n {converted_out}")

  note_repr = convert_pitch_dur_to_note_representation(converted_out)
  print(f"note_reprnote: \n {note_repr}")
  

if __name__ == '__main__':
  
  main()