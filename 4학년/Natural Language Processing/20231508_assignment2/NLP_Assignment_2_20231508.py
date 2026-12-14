import torch
from pathlib import Path
import random
from torch.utils.data import DataLoader
from torch.nn.utils.rnn import PackedSequence, pad_packed_sequence, pack_sequence
import torch
from tqdm.auto import tqdm
from typing import List, Tuple, Union

from assignment2_pre_defined import get_train_txt_paths_in_split, SentimentModel, read_txt, make_vocab_from_txt_fns, Tokenizer




class IMDbData:
  def __init__(self, path_list):
    self.paths = path_list
    self.tokenizer = Tokenizer()
  
  def __len__(self):
    return len(self.paths)


  def __getitem__(self, idx):
    pth = self.paths[idx]
    txt_string = read_txt(pth)
    tokens = self.tokenizer(txt_string)
    label = 1 if 'pos' in str(pth) else 0
    return tokens, label

class Str2Idx2Str:
  def __init__(self, vocab):
    self.idx2str = list(vocab)
    self.str2idx = {word: i for i, word in enumerate(self.idx2str)}

    self.unknown_idx = len(self.str2idx)
    self.idx2str.append("UNKNOWN")
  
    
  
  def __call__(self, alist):
    if not alist:
      return []

    # 중첩 리스트인 경우 재귀 처리
    if isinstance(alist[0], list):
      return [self(sublist) for sublist in alist]

      # 문자열 리스트 → 인덱스 리스트
    if isinstance(alist[0], str):
      return [self.str2idx.get(word, self.unknown_idx) for word in alist]

    # 인덱스 리스트 → 문자열 리스트
    if isinstance(alist[0], int):
      return [self.idx2str[idx] for idx in alist]


class PackCollateWithConverter:
  def __init__(self, converter):
    self.converter = converter
  
  def __call__(self, batch):
    txts = [sample[0] for sample in batch]
    labels = [sample[1] for sample in batch]

    txts_in_idxs = self.converter(txts)  # list of list of int
    word_sentences_in_idxs = [torch.LongTensor(seq) for seq in txts_in_idxs]
    label_tensor = torch.FloatTensor(labels)

    assert isinstance(word_sentences_in_idxs, list), f"txts_in_idxs has to be a list, not {type(word_sentences_in_idxs)}"
    assert isinstance(word_sentences_in_idxs[0], torch.LongTensor), f"An elmenet of txts_in_idxs has to be a torch.LongTensor, not {type(word_sentences_in_idxs[0])}"
    assert isinstance(label_tensor, torch.FloatTensor), f"labels has to be a torch.FloatTensor, not {type(label_tensor)}"
    assert label_tensor[-1] == batch[-1][1], "i-th element of labels has to be "

    packed_sequence = pack_sequence(word_sentences_in_idxs, enforce_sorted=False)

    return packed_sequence, label_tensor
  

def get_binary_cross_entropy_loss(pred, target, eps=1e-8):
  loss = -(target * torch.log(pred + eps) + (1 - target) * torch.log(1 - pred + eps))
  return loss.mean()



class Trainer:
  def __init__(self, model, optimizer, loss_fn, train_loader, valid_loader, device):
    self.model = model
    self.optimizer = optimizer
    self.loss_fn = torch.nn.BCELoss()
    self.train_loader = train_loader
    self.valid_loader = valid_loader
    
    self.model.to(device)
    
    self.best_valid_accuracy = 0
    self.device = device
    
    self.training_loss = []
    self.training_acc = []
    self.validation_loss = []
    self.validation_acc = []

  def save_model(self, path='imdb_sentiment_model.pt'):
    torch.save({'model':self.model.state_dict(), 'optim':self.optimizer.state_dict()}, path)
    
  def train_by_num_epoch(self, num_epochs):
    for epoch in range(num_epochs):
      self.model.train()
      for batch in tqdm(self.train_loader, leave=False):
        loss_value, acc = self._train_by_single_batch(batch)
        self.training_loss.append(loss_value)
        self.training_acc.append(acc)

      self.model.eval()
      validation_loss, validation_acc = self.validate()
      self.validation_loss.append(validation_loss)
      self.validation_acc.append(validation_acc)
      
      print(f"Epoch {epoch+1}, Training Loss: {loss_value:.4f}, Training Acc: {acc:.4f}, Validation Loss: {validation_loss:.4f}, Validation Acc: {validation_acc:.4f}")
      if validation_acc > self.best_valid_accuracy:
        print(f"Saving the model with best validation accuracy: Epoch {epoch+1}, Acc: {validation_acc:.4f} ")
        self.save_model('imdb_sentiment_model_best_py_test.pt')
      else:
        self.save_model('imdb_sentiment_model_last_py_test.pt')
      self.best_valid_accuracy = max(validation_acc, self.best_valid_accuracy)

  def _get_accuracy(self, pred, target, threshold=0.5):
    predicted_labels = (pred > threshold).float()
    accuracy = (predicted_labels == target).float().mean().item()
    return accuracy

  def _get_loss_and_acc_from_single_batch(self, batch):
    x, y = batch
    x = x.to(self.device)
    y = y.to(self.device)

    pred = self.model(x)
    loss = self.loss_fn(pred, y)
    acc = self._get_accuracy(pred, y)
    return loss, acc
      
  def _train_by_single_batch(self, batch):
    self.optimizer.zero_grad()
    loss, acc = self._get_loss_and_acc_from_single_batch(batch)
    loss.backward()
    self.optimizer.step()
    return loss.item(), acc

    
  def validate(self, external_loader=None):

    ### Don't change this part
    if external_loader and isinstance(external_loader, DataLoader):
      loader = external_loader
      print('An arbitrary loader is used instead of Validation loader')
    else:
      loader = self.valid_loader

    self.model.eval()

    total_loss = 0.0
    total_acc = 0.0
    num_batches = 0

    with torch.no_grad():
      for batch in loader:
        loss, acc = self._get_loss_and_acc_from_single_batch(batch)
        total_loss += loss.item()
        total_acc += acc
        num_batches += 1

    return total_loss / num_batches, total_acc / num_batches


def main():
  train_path = Path('aclImdb/train')
  test_path = Path('aclImdb/test')
  train_pths, valid_pths = get_train_txt_paths_in_split(train_path)
  test_pths = list(test_path.rglob("*.txt"))

  print(f"Number of training data: {len(train_pths)}, validation data: {len(valid_pths)}, test data: {len(test_pths)}")

  tokenizer = Tokenizer()
  entire_vocab = make_vocab_from_txt_fns(train_pths, tokenizer)
  min_count = 5
  vocab = sorted([token for token, count in entire_vocab.items() if count >= min_count])

  print(f"Number of tokens in the entire vocabulary: {len(entire_vocab)}")
  print(f"Number of tokens in the vocabulary with min_count = {min_count}: {len(vocab)}")
  print(f"First 10 tokens in the vocabulary: {vocab[:10]}")
  print(f"Last 10 tokens in the vocabulary: {vocab[-10:]}")
  print(f"Middle 10 tokens in the vocabulary: {vocab[len(vocab)//2-5:len(vocab)//2+5]}")

  trainset = IMDbData(train_pths)
  validset = IMDbData(valid_pths)
  short_validset = IMDbData(valid_pths[:100])
  testset = IMDbData(test_pths)

  assert len(trainset) == 20000 and len(validset) ==5000 and len(short_validset)==100
  assert len(trainset[0]) == 2
  assert trainset[154][0][10:15] == ['ends', 'right', 'after', 'this', 'little'], "Error in the trainset __getitem__ output"
  assert trainset[594][1] == 0 and trainset[523][1] == 1 and trainset[1523][1] == 0, "Error in the trainset __getitem__ output"

  print("Passed all the test cases!")

  
  converter = Str2Idx2Str(vocab)
  input_sentence = trainset[0][0][:20] #0th sample, text (instead of label), first 20 words
  print(f"Input sentence: {input_sentence}")
  print(f"Converted sentence: {converter(input_sentence)}")
  print(f"Re-converted sentence: {converter(converter(input_sentence))}")
  print(f"Result for a list of sentences/ input_list: {[trainset[i][0][:5]for i in range(1,5)]}, output_list: {converter([trainset[i][0][:5]for i in range(1,5)])}")

  pack_collate = PackCollateWithConverter(converter)
  train_loader = DataLoader(trainset, batch_size=32, collate_fn=pack_collate, shuffle=True)
  batch = next(iter(train_loader))
  print('A batch looks like this: ', batch)

  train_loader = DataLoader(trainset, batch_size=2, collate_fn=pack_collate, shuffle=True)
  model = SentimentModel(len(converter.idx2str), hidden_size=32, num_layers=1)
  batch = next(iter(train_loader))
  print(f"Model output: {model(batch[0])}")

  test_pred_case = torch.Tensor([9.9894e-01, 2.2645e-03, 1.8131e-01, 8.0153e-03, 9.9972e-01, 1.0378e-03,
        9.9949e-01, 9.9967e-01, 6.4150e-03, 9.9912e-01, 9.9896e-01, 1.4350e-01,
        9.9896e-01, 2.1979e-02, 9.9976e-01, 4.5389e-03, 9.9906e-01, 1.0633e-02,
        9.9749e-01, 5.5501e-04, 7.0052e-04, 2.9509e-04, 3.2752e-04, 9.9940e-01,
        4.5912e-04, 9.9969e-01, 6.0225e-03, 9.9974e-01, 9.9907e-01, 9.9942e-01,
        4.0911e-01, 2.8850e-01])
  test_target_case = torch.Tensor([1., 0., 0., 0., 1., 0., 1., 1., 0., 1., 1., 1., 1., 0., 1., 0., 1., 0.,
          1., 0., 0., 0., 0., 1., 0., 1., 0., 1., 1., 1., 0., 0.])

  your_result = get_binary_cross_entropy_loss(test_pred_case, test_target_case)
  print(f"Your BCE result: {your_result}")
  
  trainset.paths = trainset.paths[:100]
  testset.paths = testset.paths[:100]
  optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
  train_loader = DataLoader(trainset, batch_size=16, collate_fn=pack_collate, shuffle=True, drop_last=True)
  test_loader = DataLoader(testset, batch_size=16, collate_fn=pack_collate)
  short_valid_loader = DataLoader(short_validset, batch_size=50, collate_fn=pack_collate)

  trainer =  Trainer(model, optimizer, get_binary_cross_entropy_loss, train_loader, short_valid_loader, device='cuda')

  trainer.model.train()
  train_batch = next(iter(trainer.train_loader)) # get a batch from train_loader

  loss_track = []
  for _ in range(10):
    loss_value, acc = trainer._train_by_single_batch(train_batch) # test the trainer
    loss_track.append(loss_value)

  assert isinstance(loss_value, float) and loss_value > 0,  "The return of trainer._train_by_single_batch has to be a single float value that is larger than 0"
  print(f"Loss value for 10 repetition for the same training batch is  {[f'{loss:.4f}' for loss in loss_track]}")


  validation_loss, validation_acc = trainer.validate(short_valid_loader)
  assert isinstance(validation_loss, float) and isinstance(validation_acc, float), "Both return value of trainer.validate has to be float"
  assert validation_loss > 0, "Validation Loss has to be larger than 1"
  assert 0 <= validation_acc <= 1, "Validation Acc has to be between 0 and 1"

  print(f"Valid loss: {validation_loss}, Accuracy: {validation_acc}")


  trainer.train_by_num_epoch(1)
  print(f"Last 5 Training loss: {trainer.training_loss[-5:]}")


if __name__ == "__main__":
  main()
