OPENQASM 2.0;
include "qelib1.inc";
qreg q[5];
cx q[0],q[2];
id q[4];
cx q[1],q[3];
cx q[3],q[4];
