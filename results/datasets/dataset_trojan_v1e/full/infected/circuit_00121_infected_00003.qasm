OPENQASM 2.0;
include "qelib1.inc";
qreg q[8];
u(0,0,pi/8) q[5];
cx q[5],q[0];
u(0,0,-pi/8) q[0];
cx q[5],q[0];
u(0,0,pi/8) q[0];
